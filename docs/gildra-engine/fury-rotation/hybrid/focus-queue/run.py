"""Launch identical 224-job queues. The pilot depth is a stress case for elimination."""

import gzip
from pathlib import Path
import sys

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "identity-replay"))
import collect

r = collect.r
measure = r.measure
SEED = 67122901
N = 32
F = 256


def run(exe, out):
    r.GROUPS = N
    out.mkdir()
    for mode in ("full", "focus"):

        def call(args):
            opts = ["--priority", "enrage", "--final-groups", str(F)]
            if mode == "focus":
                opts.append("--focus-final")
            return measure(args[:-14] + opts + args[-14:])

        r.measure = call
        target = out / mode
        r.record(
            exe,
            target,
            profiles=collect.PROFILES,
            seeds={"plate": SEED},
            memory_mib=192,
            series=lambda: [("plate", range(14), 3)],
        )
        (data,) = target.glob("*.json")
        (target / "queue.json.gz").write_bytes(
            gzip.compress(data.read_bytes(), mtime=0)
        )
        data.unlink()


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))
