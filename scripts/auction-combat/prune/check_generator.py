"""Generate and mutate the passive-neck table with the pinned auction checkout."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

root, database, pgo, output = (Path(s).resolve() for s in sys.argv[1:])
src = Path(__file__).resolve().parent
probe = root/"cmd/gildra-probe"
source = (src/"certificate_test.go.txt").read_text()
if output.exists():
    raise ValueError("use a fresh output")
with tempfile.TemporaryDirectory() as work:
    trial = Path(work)/"certificate_test.go"
    overlay = Path(work)/"overlay.json"
    overlay.write_text(json.dumps({"Replace": {
        str(probe/"equipment.go"): str(src/"equipment.go.txt"),
        str(probe/"certificate_test.go"): str(trial),
    }}))
    for old, new in [
        ("", ""),
        ("core.ItemEquipmentBaseStats(a) != core.ItemEquipmentBaseStats(b)", "false"),
        ("v.RandPropPoints = 0", "v.RandPropPoints = 0\n v.RandomSuffix.ID = 0"),
        ("return reflect.DeepEqual(a, b)", "return reflect.DeepEqual(a, a)"),
    ]:
        if old and source.count(old) != 1:
            raise ValueError("stale mutant")
        trial.write_text(source.replace(old, new))
        env = dict(os.environ, CGO_ENABLED="0", GOMAXPROCS="2", CERTIFICATE=str(output),
                   NECK_DB="" if old else str(database))
        cmd = ["go", "test", "-vet=off", "-count=1", "-overlay="+str(overlay), "-trimpath",
               "-buildvcs=false", "-pgo="+str(pgo), "-tags=with_db", "-run", "^TestCertificate$",
               "./cmd/gildra-probe"]
        result = subprocess.run(cmd, env=env, cwd=root, capture_output=True, text=True)
        if (not old and result.returncode) or (old and "false certificate" not in result.stdout):
            raise ValueError((old, result.stdout[-300:], result.stderr[-300:]))
        print(old or "control", flush=True)
