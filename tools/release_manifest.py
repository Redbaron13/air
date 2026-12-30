"""Refresh distribution checksums from the repository root before cutting a release."""
import hashlib
import json
from pathlib import Path

root=Path(__file__).resolve().parents[1]
paths=[root/"airfile-run",root/"server.ts",root/"bun.lock",root/"package.json"]
for folder,patterns in {"airfile":["*.py","*.js","*.html","*.yaml","*.command","samples/*"],
                        "config":["*.json"],
                        "pipeline":["**/*.py","**/*.sql","**/*.json","requirements.txt"],
                        "src":["**/*.ts"],"public":["**/*.html","**/*.js"]}.items():
    for pattern in patterns:paths.extend((root/folder).glob(pattern))
files={p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(set(paths)) if p.is_file() and "_work" not in str(p)}
(root/"airfile/release.json").write_text(json.dumps({"version":"3.0.0","files":files},indent=2)+"\n")
