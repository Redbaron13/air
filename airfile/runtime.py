"""Process bind settings shared by the operator desk and the private console.

The default remains loopback. A container or Cloud Run service sets
AIRFILE_BIND_HOST=0.0.0.0 and lists its public host in AIRFILE_ALLOWED_HOSTS.
Neither setting turns on AIRFILE production mode.
"""
import os


def bind_host():
    host = os.environ.get("AIRFILE_BIND_HOST", "127.0.0.1").strip() or "127.0.0.1"
    if host not in {"127.0.0.1", "0.0.0.0", "::1"} and not host.replace(".", "").isdigit():
        # Hostnames are not bind addresses. Use an IP or the two loopback names above.
        if host != "localhost":
            raise ValueError("AIRFILE_BIND_HOST must be 127.0.0.1, localhost, ::1, or 0.0.0.0.")
    return host


def allowed_hosts(port):
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    for item in os.environ.get("AIRFILE_ALLOWED_HOSTS", "").split(","):
        item = item.strip()
        if not item:
            continue
        hosts.add(item if ":" in item else f"{item}:{port}")
    return hosts
