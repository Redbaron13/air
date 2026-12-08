"""Launch a disposable, populated workflow desk with synthetic files and test backup media."""
import argparse
import contextlib
import json
import os
import tempfile
import uuid
from pathlib import Path

from airfile import demo, overview, serve
from controls import act
from engine import cycle, db, init
from workflows import finished, run_one


def populate(base):
    state = base / "state"
    target = base / "demo-drive"
    target.mkdir()
    (target / ".airfile-target.json").write_text(json.dumps({"tier": "A", "id": str(uuid.uuid4())}))
    os.environ["AIRFILE_BACKUP_A"] = str(target)
    init(state)
    demo(state)
    cycle(state, True)
    inventory = overview(state)
    master = next(item["operation"] for item in inventory["receipts"] if item["kind"] == "media")
    batch = next(item["id"] for item in inventory["batches"] if item["lane"] == "current")

    def complete(action, **options):
        job = act(state, {"action": action, **options})["id"]
        run_one(state)
        with contextlib.closing(db(state)) as conn:
            return job, finished(conn, job, action)

    act(state, {"action": "reserve", "key": "demo-box-01"})
    render, preview = complete("render", op=master)
    complete("deliver", job="BAM-DEMO", items=[{"id": render, "hash": preview["hash"]}])
    archive, _ = complete("archive", batch=batch, **{"class": "restricted"})
    backup, copy = complete("protect", archive=archive, tier="A")
    complete("restore", backup=backup, hash=copy["hash"], approve=True, drill="demo-drill")
    return state


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()
    # The demo always uses new local state and disconnected sample media.
    for name in list(os.environ):
        if name.startswith("AIRFILE_"):
            del os.environ[name]
    with tempfile.TemporaryDirectory(prefix="airfile-desk-") as folder:
        serve(populate(Path(folder)), args.port, args.open)
