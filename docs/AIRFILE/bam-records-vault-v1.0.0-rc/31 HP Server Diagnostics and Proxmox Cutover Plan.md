---
title: "HP Server Diagnostics and Proxmox Cutover Plan"
version: 1.0.0-rc
date: 2026-12-24
status: "Approved direction — HP server NOT yet running Proxmox; execute diagnostics before cutover"
owner: roK
---

# HP Server Diagnostics & Proxmox Cutover Plan

Back to [[00 Start Here]]. Related: [[08 Storage and Tiers]], [[10 Backups and Deletion Gate]], [[17 Access and Go-Live Security Gate]], [[27 Lightroom Classic and Creative Software Integration]], [[29 Paperless-ngx Integration Architecture]], [[30 Master Architecture, Conflict Audit and Network Topology]].

## 1. Confirmed Architecture Role (Kevin, Dec 24, 2026)

- **HP Server (Proxmox VE — NOT YET INSTALLED):** Confirmed **primary LAN compute host** running:
  - **VM/CT 101 — Paperless-ngx Stack:** Paperless-ngx + dedicated `paperless_app` PostgreSQL DB + Redis + Celery + **Apache Tika** + **Gotenberg** (`PAPERLESS_CONSUMER_POLLING_INTERVAL=30`).
  - **VM/CT 102 — Pipeline & ID Worker:** `svc-records`, `svc-ingest`, **`id_service` standby #1** (behind Hetzner primary via `sync.writer_lease` fencing epochs), sync agent, timers.
  - **VM/CT 103 — Local AI (Ollama):** Vision alt-text (`qwen2.5-vl:3b` or GPU-appropriate model) + **air-gapped private/OPRA/medical/benefits document summarization** (zero cloud egress!).
  - **VM/CT 104 — WebODM / Photogrammetry:** 300–1,500-frame drone mapping missions → GeoTIFF orthomosaic / 3D mesh (`M` role, `mission_set_id`).
- **`bamnas` (UGREEN UGOS, 2×16 TB RAID 1):** Pure **durable storage**, btrfs snapshots, `G_OriginalMedia` (read-only SMB for Lightroom), `M_Medialibrary`, `A_Archives`, `R_OPRA`, `K_Personal`, `TimeMachine` (2 TB), `C_CopyBackups`, `id_service` standby #2.
- **Hetzner Server:** Public website + **`id_service` primary** (Tailscale-only API).
- **Cold Tier B3 (Interim):** **Existing 5 TB external drive scoped strictly to Priority Tiers 1–4** (`1` registries/counter dump, `2` Paperless exports, `3` `R_OPRA`, `4` `A_Archives`) until a ≥16–20 TB drive is acquired.

---

## 2. Phase 1 — Pre-Proxmox Hardware Inventory & Existing-Data Safety (NO Wiping Yet!)

> [!CAUTION]
> **Before installing Proxmox VE (which reformats the boot disk):** confirm whether the HP server currently holds **any** OS, files, VMs, Docker volumes, or databases that must be backed up off-host first!

Record every `[U]` value before proceeding:
- [ ] **Model & Service Tag / Serial** (chassis, BIOS/UEFI version, iLO / AMT out-of-band management IP & status)
- [ ] **CPU:** Exact model, cores/threads, `VT-x`/`AMD-V` & `VT-d`/`AMD-Vi` (IOMMU) enabled in BIOS
- [ ] **RAM:** Total GB, ECC vs non-ECC, DIMM slot layout, rated vs running clock speed
- [ ] **Storage:** Every drive (`lsblk -o NAME,SIZE,MODEL,SERIAL,ROTA,TRAN`), NVMe/SATA/SAS controller (RAID card vs HBA IT-mode — **note:** Proxmox ZFS prefers HBA/IT-mode, **not** hardware RAID!)
- [ ] **GPU (if present):** Exact model & VRAM (`nvidia-smi` / `lspci | grep -i vga`) — sizes Ollama models (`qwen2.5-vl:3b` vs larger)
- [ ] **NICs:** Speed (1GbE / 2.5GbE / 10GbE), MAC addresses, switch port, link stability
- [ ] **Power / UPS:** PSU redundancy, UPS model/USB telemetry (`nut`), BIOS `"Restore on AC Power Loss = Last State / Power On"`
- [ ] **Existing data check:** Full directory listing + SHA-256 manifest of anything worth keeping copied to `bamnas/T_Transfer/hp-server-pre-proxmox-<YYYYMMDD>/`

---

## 3. Phase 2 — Full Diagnostic Stress Test Suite (Pass ALL Before Cutover!)

Run from a **bootable Linux Live USB** (Debian/Ubuntu/SystemRescue) — **zero modification to internal disks** until verified:

| Diagnostic Area | Tool / Command | Duration | Pass Criteria |
| :--- | :--- | :--- | :--- |
| **Memory (RAM)** | **Memtest86+** (bootable ISO) | **2–4 full passes** (overnight preferred) | **0 errors** across all addresses/DIMMs |
| **Drive Health (SMART)** | `smartctl -x /dev/sdX` & `smartctl -t long /dev/sdX` (all drives + NVMe `nvme smart-log`) | Short (2m) + Long (1–4h) | `PASSED`, **0** reallocated sectors / pending sectors / uncorrectable errors / CRC errors; check power-on hours & wear % |
| **CPU & Thermal Stability** | `stress-ng --cpu 0 --verify --metrics-brief --timeout 30m` + `sensors` | 30–60 min | **0 verification failures**, no thermal throttling (>85–90°C sustained flags repaste/fan clean) |
| **Storage I/O & Integrity** | `fio` random 4K + sequential R/W benchmark; non-destructive `badblocks -nsv` (or destructive `-wsv` only on blank drives!) | 15–30 min | No I/O errors, consistent latency, expected MB/s |
| **Network Throughput** | `iperf3 -c <bamnas_or_BAM10LPC>` (both directions, TCP + UDP) | 5 min | ≥900 Mbps on 1GbE (or ≥8.5 Gbps on 10GbE), **0% packet loss**, 0 NIC errors (`ip -s link`) |
| **PCIe / IOMMU / GPU** | `dmesg | grep -iE 'error|aer|iommu|nvme|mce'` + GPU burn test if GPU present | 15 min | **0** MCE/AER/PCIe bus errors; GPU passes compute check |
| **Power & Boot Test** | Simulated power-loss / reboot cycle + BIOS AC-restore test | 5 min | Clean headless POST & reboot; BIOS clock/CMOS battery intact |

**Go / No-Go Gate:** Any RAM error, SMART failing/pending sector, MCE error, or thermal shutdown **blocks Proxmox installation** until the faulty DIMM, drive, fan, or PSU is replaced.

---

## 4. Phase 3 — Proxmox VE Installation & Base Hardening

1. **Install Proxmox VE 8.x/9.x** on a dedicated mirrored boot SSD/NVMe (`ZFS RAID1` if 2× boot drives, or single SSD + automated `/etc/pve` backup to `bamnas`).
2. **Disable enterprise repo / enable `no-subscription` repo** (if unlicensed); run full `apt update && apt full-upgrade`.
3. **Storage pools:**
   - `rpool` (NVMe/SSD): OS + VM/CT disks + Postgres WAL + Redis + Ollama models (fast IOPS!)
   - **Do NOT put `G_OriginalMedia` on HP Proxmox** — mount `bamnas` shares over dedicated LAN VLAN with **least-privilege accounts** (NFS/SMB read-only for `G_OriginalMedia`, RW only for `staging/`).
4. **Static LAN IP + Tailscale:** Install Tailscale on Proxmox host (`tag:hypervisor`) or subnet-tagged inside VMs; restrict Proxmox GUI (`:8006`) strictly to **LAN admin + Tailscale owner ACL**; enable **2FA (TOTP)** on `root@pam` immediately.
5. **Automated host backups:** Configure Proxmox Backup (`vzdump` nightly/weekly snapshot to `bamnas/C_CopyBackups/proxmox/` + encrypted B2 tier for VM configs!).
6. **UPS monitoring:** Configure `nut` client/server to cleanly shut down VMs before battery exhaustion.

---

## 5. Phase 4 — VM / LXC Provisioning Plan

> **Note (2027-01-01):** Proxmox enforces VMID `>= 100`. Local/core infra VMs occupy **`100`–`102`** (`deb-core`, `auth-ca`, `bam-hub`; future local utility VMs in `103`–`109`, IP last octets `.10`–`.90`). **BAM workloads** use VMIDs **`110`–`190`** in `10s` increments (`110`, `120`, `130`). **Non-BAM Records Management** uses VMIDs **`300`–`390`** (`300` `paperless`). Current host baseline is **15.6 GiB RAM** and **2× 2 TB HDD ZFS mirror** (no SSD/NVMe yet), so upgrade RAM (≥64 GB) + SSD/NVMe before running heavy workloads (`110`, `130`). Real LAN/VLAN/Tailnet IPs live in the private network reference doc (never committed to this public repo).

| ID | Guest Name | Type | Starting Sizing `[R]` | Network / Access | Services |
| :-: | :--- | :---: | :--- | :--- | :--- |
| `110` | `bam-webodm` | VM (Docker) | 8+ vCPU, 32+ GB RAM, 250+ GB scratch SSD | LAN + Tailnet (`tag:worker`) | WebODM (reads `mission_set_id` frames, writes GeoTIFF/mesh to `M_Medialibrary/current/<job>/maps/`) |
| `120` | `bam-pipeline` | LXC or VM | 4 vCPU, 8 GB RAM, 100 GB SSD | LAN + Tailnet (`tag:worker`) | `svc-records`, `svc-ingest`, **`id_service` standby #1**, sync agent, systemd timers |
| `130` | `bam-ollama` | VM (GPU passthrough if available) | 8 vCPU, 16–32 GB RAM, 120 GB SSD | **LAN/Tailnet ONLY — ZERO outbound internet!** *(WAN-block rule pre-staged)* | Ollama (`qwen2.5-vl:3b`+); private/OPRA/medical/benefits AI |
| `300` | `paperless` | VM (Docker) | 4 vCPU, 8 GB RAM, 80 GB SSD | LAN + Tailnet (`tag:worker`) | Records Mgmt (non-BAM): Paperless-ngx (`3.5.1+`, SHA-256), dedicated `paperless_app` PG, Redis, Celery, **Apache Tika**, **Gotenberg** |

*(Size final vCPU/RAM allocations down gracefully if Phase 1 reveals <64 GB RAM total — prioritize `300` Paperless and `120` Pipeline first, `130` Ollama second, `110` WebODM on-demand!)*

---

## 6. Phase 5 — Cutover Verification & Sign-Off Checklist

- [ ] All Phase 2 diagnostic logs saved in `bamnas/A_Archives/` (dated report + SMART baseline).
- [ ] Proxmox reboot test: all AIRFILE VMs (`110`, `120`, `130`, `300`, plus core `100`–`102`) auto-start cleanly and reconnect to `bamnas` mounts (`_netdev`, systemd mount retry).
- [ ] `300` Paperless-ngx passes pre-flight (`29` §6): `.docx`/`.xlsx`/`.eml`/`.msg` ingest via Tika/Gotenberg, V01+V02 Canon DR-C225 ASN rescan works without unique crash, `document_exporter` → `importer` drill passes.
- [ ] `120` `id_service` standby #1 passes simulated Hetzner failover test (`sync.writer_lease` `fencing_epoch` increments cleanly; 0 split-brain IDs).
- [ ] `130` Ollama passes firewall egress test (`curl https://example.com` **blocked**) and returns real `alt_text` on a sample drone image.
- [ ] `110` WebODM processes one 50-frame sample mission end-to-end into `M_Medialibrary/current/<job>/maps/`.
- [ ] Nightly `vzdump` backup + single-VM restore drill verified.
