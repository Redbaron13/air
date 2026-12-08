"""Read-only diagnostic. No credentials or configured command arguments are printed."""
import importlib.util
import json
import os
import shutil
import sys
import production
from repository import code_status

def main():
    report=code_status("--online" in sys.argv)
    report["tools"]={k:bool(shutil.which(k)) for k in ("ffmpeg","ffprobe","pdftoppm","git")}
    report["scanner_modules"]={k:importlib.util.find_spec(k) is not None for k in ("PIL","zxingcpp")}
    report["mode"]=os.environ.get("AIRFILE_MODE","pilot")
    if os.environ.get("AIRFILE_BAMID_ID") or production.enabled():
        try:report["issuer"]=production.authority()
        except Exception as exc:report["issuer_error"]=str(exc)
    print(json.dumps(report,indent=2))
    return int(bool(report["changed"] or report.get("issuer_error")))

if __name__=="__main__":sys.exit(main())
