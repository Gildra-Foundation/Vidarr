"""Mutation checks for overlap admission. Use go test overlays only."""
import json
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[3]/"backend"
src = root/"internal/rotationlab/auction_warmup.go"
original = src.read_text()
with tempfile.TemporaryDirectory() as work:
    path = Path(work)/"auction_warmup.go"
    overlay = path.with_suffix(".json")
    overlay.write_text(json.dumps({"Replace": {str(src): str(path)}}))
    for old, new in [
        ("", ""),
        ("w.active != key", "w.active == key"),
        ("w.joined ||", "!w.joined ||"),
        ("return w.read(key)", "return batchMeasurement{}, nil"),
        ("owner, e.auctionBinary, input", "e.auctionBinary, input"),
        ("owner, e.auctionBinary, input", "owner, e.auctionBinary"),
    ]:
        if old and original.count(old) != 1:
            raise ValueError(old)
        path.write_text(original.replace(old, new))
        cmd = ["go", "test", "-timeout=6s", "-vet=off", "-overlay="+str(overlay),
               "-run", "TestJoin|TestAuctionWarmScope", "./internal/rotationlab"]
        out = subprocess.run(cmd, cwd=root, capture_output=True, text=True)
        if (not old and out.returncode) or (old and (not out.returncode or "--- FAIL:" not in out.stdout)):
            raise ValueError((old, out.stderr[-280:], out.stdout[-280:]))
        print(old or "control", flush=True)
