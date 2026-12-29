"""Measure resident cost and check result stability when adding four actors."""

import gzip
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys
import tempfile

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "identity-replay"))
import compare as replay
from record import DATA, FIX, JOBS, encode, measure

need = replay.require
N = 8
SEED = 68291204
SCHEDULE = [(34, 8), (38, 8), (38, 1)]


def profiles(folder):
    source = replay.table(replay.INPUT / "cases.csv")
    for row in source:
        b = (replay.INPUT / row["profile"]).read_bytes()
        need(sha256(b).hexdigest() == row["sha256"], row)
        (folder / row["profile"]).write_bytes(b)
        yield row
    for series in ("racial-cli", "conditional-races"):
        run = runpy.run_path(str(BASE / series / "record_cli.py"))
        yield from run["generate"](folder)
    for level in ("81", "90"):
        (old,) = [r for r in source if r["level"] == level and r["race"] == "human"]
        text = (replay.INPUT / old["profile"]).read_text()
        for race in ("orc", "troll"):
            name = old["profile"].replace("human", race)
            b = (
                text.replace('-human"', f'-{race}"')
                .replace("race=human", f"race={race}")
                .encode()
            )
            (folder / name).write_bytes(b)
            yield dict(old, profile=name, race=race, sha256=sha256(b).hexdigest())


def blob(rows):
    return (encode(rows) + "\n").encode()


def collect(exe, dest):
    dest.mkdir()
    with tempfile.TemporaryDirectory() as work, (dest / "timing.jsonl").open(
        "x"
    ) as stream:
        tmp = Path(work)
        specs = list(profiles(tmp))
        need(len(specs) == len({r["sha256"] for r in specs}) == 38, "profiles")
        latest = None
        for num, workers in SCHEDULE:
            paths = [str(tmp / r["profile"]) for r in specs[:num]]
            out = tmp / f"{num}-{workers}"
            _, cost = measure(
                [
                    str(exe),
                    "plate",
                    str(DATA),
                    str(FIX),
                    paths[0],
                    str(workers),
                    "3",
                    str(SEED),
                    str(N),
                    str(out),
                    "--priority",
                    "enrage",
                    "--memory-mib",
                    "192",
                    *(arg for path in paths[1:] for arg in ("--also", path)),
                    JOBS[replay.JOB],
                ]
            )
            complete = json.loads((out / "complete.json").read_bytes())
            r = json.loads((out / "resources.json").read_bytes())
            rows = [
                dict(
                    {
                        f.stem: json.loads(f.read_bytes())
                        for f in (out / str(i)).glob("*.json")
                    },
                    summary=job,
                )
                for i, job in enumerate(complete["jobs"])
            ]
            need(len(rows) == num, num)
            if latest is not None:
                need(
                    rows[: len(latest)] == latest,
                    (num, workers, "order or score changed"),
                )
            latest = rows
            print(
                encode(
                    dict(
                        size=num,
                        workers=workers,
                        digest=sha256(blob(rows)).hexdigest(),
                        complete=complete,
                        resources=r,
                        **cost,
                    )
                ),
                file=stream,
                flush=True,
            )
            print(num, workers, cost, flush=True)
        (dest / "actors.json.gz").write_bytes(gzip.compress(blob(latest), mtime=0))


if __name__ == "__main__":
    collect(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))
