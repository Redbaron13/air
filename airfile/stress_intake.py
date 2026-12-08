"""Run a reproducible small-file backlog, concurrent reservation and replay benchmark."""
import concurrent.futures
import contextlib
import json
import os
import tempfile
from pathlib import Path
from time import perf_counter

from controls import act
from engine import cycle, db, init, stage


def measure(base):
    state = base / "state"
    init(state)
    source = base / "snapshot"
    source.mkdir()
    start = perf_counter()
    for n in range(1000):
        (source / f"scan-{n:04}.txt").write_text(f"synthetic-record-{n % 250}\n")
    stage(state, source, "historical", "benchmark", "first")
    cycle(state, True)
    first = perf_counter() - start
    start = perf_counter()
    cycle(state, True)
    replay = perf_counter() - start
    with contextlib.closing(db(state)) as conn:
        arrivals, unique = conn.execute("SELECT count(*),count(DISTINCT hash) FROM receipts").fetchone()
        ops = conn.execute("SELECT count(*) FROM ops").fetchone()[0]
    def reserve(n):
        return act(state, {"action": "reserve", "key": f"bench-{n % 20}"})["doc"]
    start = perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        labels = list(pool.map(reserve, range(200)))
    elapsed = perf_counter() - start
    assert (arrivals, unique, ops, len(set(labels))) == (1000, 250, 250, 20)
    assert all(doc == labels[i % 20] for i, doc in enumerate(labels))
    return {"arrivals_after_replay": arrivals, "unique_contents": unique, "operations": ops,
            "concurrent_requests": 200, "reserved_labels": len(set(labels)), "threads": 8,
            "generate_stage_process_s": round(first, 3), "rescan_s": round(replay, 3),
            "reservations_s": round(elapsed, 3)}


if __name__ == "__main__":
    for name in tuple(os.environ):
        if name.startswith("AIRFILE_"):
            del os.environ[name]
    with tempfile.TemporaryDirectory() as temp:
        print(json.dumps(measure(Path(temp))))
