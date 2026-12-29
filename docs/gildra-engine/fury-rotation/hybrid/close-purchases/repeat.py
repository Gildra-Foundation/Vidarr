"""Only unresolved decisions, new random blocks after both previous stages."""

import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "equipped-market"
sys.path.insert(0, str(HERE.parent / "party-market"))
import record as reference

ORIGINAL = json.loads(next((BASE / "runs").glob("plate-0+*.json")).read_bytes())
JOBS = [i for i, r in enumerate(ORIGINAL) if r["summary"]["unresolved"]]
GROUPS = 65536


def following(seed, groups):
    return (seed + groups * (0x9E3779B97F4A7C15 << 32)) % 2**64


SEED = following(921753, 4096 + 16384)


def measure(exe):
    with tempfile.TemporaryDirectory() as work:
        out = Path(work) / "out"
        _, time = reference.measure(
            [
                str(exe),
                "plate",
                str(reference.DATA),
                str(reference.FIX),
                str(BASE / "hero.simc"),
                "8",
                "3",
                str(SEED),
                str(GROUPS),
                str(out),
                "--memory-mib",
                "160",
                *[reference.JOBS[i // 3] for i in JOBS],
            ]
        )
        result = dict(
            timing=time,
            resources=json.loads((out / "resources.json").read_bytes()),
            complete=json.loads((out / "complete.json").read_bytes()),
            rows=[
                {
                    p.stem: json.loads(p.read_bytes())
                    for p in (out / str(i)).glob("*.json")
                }
                for i in range(len(JOBS))
            ],
        )
        print(reference.encode(result))


if __name__ == "__main__":
    measure(Path(sys.argv[1]).resolve())
