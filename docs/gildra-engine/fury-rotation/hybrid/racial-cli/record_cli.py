"""Run in standalone/retail-market using a fresh release binary on the US 1151 capture."""

from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "identity-replay"))
import compare as replay
from record import DATA, FIX, JOBS, SEEDS, encode, measure

ORIGINAL = replay.INPUT
SOURCES = {
    "draenei": "human",
    "dracthyr_horde": "tauren",
    "dracthyr_alliance": "tauren",
    "pandaren_alliance": "pandaren",
    "pandaren_horde": "pandaren",
    "kul_tiran": "highmountain_tauren",
}
GROUPS = 512
SCHEDULE = [("plate", 4), ("control", 4), ("plate", 1)]


def generate(folder):
    cases = replay.table(ORIGINAL / "cases.csv")
    for level in ("81", "90"):
        for race, source in SOURCES.items():
            (case,) = [r for r in cases if r["level"] == level and r["race"] == source]
            raw = (ORIGINAL / case["profile"]).read_bytes()
            replay.require(sha256(raw).hexdigest() == case["sha256"], case["profile"])
            name = f"Independent-{level}-{race}"
            path = folder / f"{name}.simc"
            lines = raw.decode().splitlines()
            lines[0], lines[3] = f'warrior="{name}"', f"race={race}"
            content = ("\n".join(lines) + "\n").encode()
            path.write_bytes(content)
            yield dict(
                case, profile=path.name, race=race, sha256=sha256(content).hexdigest()
            )


def collect(binary, out):
    out.mkdir()
    with TemporaryDirectory() as work, (out / "runs.jsonl").open("x") as log:
        source = Path(work)
        profiles = [str(source / r["profile"]) for r in generate(source)]
        for mode, workers in SCHEDULE:
            dest = source / f"{mode}-{workers}"
            _, cost = measure(
                [
                    str(binary),
                    mode,
                    str(DATA),
                    str(FIX),
                    profiles[0],
                    str(workers),
                    "3",
                    str(SEEDS[mode]),
                    str(GROUPS),
                    str(dest),
                    "--memory-mib",
                    "192",
                    *(arg for path in profiles[1:] for arg in ("--also", path)),
                    JOBS[replay.JOB],
                ]
            )
            complete = json.loads((dest / "complete.json").read_bytes())
            rows = [
                dict(
                    {
                        p.stem: json.loads(p.read_bytes())
                        for p in (dest / str(i)).glob("*.json")
                    },
                    summary=job,
                )
                for i, job in enumerate(complete["jobs"])
            ]
            raw = (encode(rows) + "\n").encode()
            report = out / f"{mode}.json"
            if report.exists():
                replay.require(
                    report.read_bytes() == raw, "worker count changed results"
                )
            else:
                report.write_bytes(raw)
            resources = json.loads((dest / "resources.json").read_bytes())
            print(
                encode(
                    dict(
                        mode=mode,
                        workers=workers,
                        complete=complete,
                        resources=resources,
                        digest=sha256(raw).hexdigest(),
                        **cost,
                    )
                ),
                file=log,
                flush=True,
            )
            print(mode, workers, cost, flush=True)


if __name__ == "__main__":
    collect(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))
