"""Fresh Rust queue on US 1151. Run in standalone/retail-market."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "racial-queue"))
import market
from market import replay, runner

need = replay.require
SEEDS = dict(plate=69312187, control=69332281, deep_a=69352297, deep_b=69372319)
market.TRIALS = {k: (mode, SEEDS[k], depth) for k, (mode, _, depth) in market.TRIALS.items()}
replay.SEEDS = SEEDS
market.RACES = ("dark_iron_dwarf", "maghar_orc")
original = market.generate


def accepted(folder):
    # The original Mag'har 90 eu90 is always tested separately, including the refusal.
    for case in original(folder):
        if (case["kit"], case["race"]) != ("eu90", "maghar_orc"):
            yield case
            continue
        (extra,) = [
            row
            for row in replay.table(runner.ORIGINAL / "cases.csv")
            if (row["kit"], row["race"]) == ("us90", "tauren")
        ]
        raw = (runner.ORIGINAL / extra["profile"]).read_bytes()
        need(sha256(raw).hexdigest() == extra["sha256"], "us90 input")
        data = raw.replace(
            b'warrior="Independent-90-tauren"', b'warrior="Independent-90-maghar_orc"', 1
        )
        data = data.replace(b"race=tauren\n", b"race=maghar_orc\n", 1)
        extra_name = "Independent-90-maghar_orc-us90.simc"
        (folder / extra_name).write_bytes(data)
        yield dict(case, profile=extra_name, kit=extra["kit"], sha256=sha256(data).hexdigest())


def invoke(binary, mode, profiles, dest):
    cmd = [
        binary,
        mode,
        runner.DATA,
        runner.FIX,
        profiles[0],
        "8",
        "3",
        str(SEEDS["control" if mode == "control" else "plate"]),
        str(market.N),
        dest,
        *(["--priority", "enrage"] if mode != "control" else []),
        "--memory-mib",
        "192",
        *(arg for profile in profiles[1:] for arg in ("--also", profile)),
        runner.JOBS[replay.JOB],
    ]
    return subprocess.run(cmd, capture_output=True, text=True)


def save(path, data):
    with path.open("x") as stream:
        print(runner.encode(data), file=stream)


def trace(job):
    raw = (job / "lots.jsonl").read_bytes()
    lines = raw.splitlines()
    # Drop item, price and quantity without re-serializing floating-point stats.
    # This is the tuple stream used by party-intake's uncached static control.
    decisions = sha256()
    for line in lines:
        lot, _, _, _, tail = line.split(b",", 4)
        decisions.update(lot + b"," + tail)
    return dict(
        decisions=decisions.hexdigest(),
        rows=len(lines),
        sha256=sha256(raw).hexdigest(),
        offers=[r for r in map(json.loads, lines) if r[5] in ("head", "chest")],
    )


def freeze(binary, folder):
    folder.mkdir()
    with TemporaryDirectory() as work:
        tmp = Path(work)
        profiles = [tmp / r["profile"] for r in accepted(tmp)]
        dest = tmp / "audit"
        result = invoke(binary, "audit", profiles, dest)
        need(result.returncode == 0, result.stderr)
        expected = dict(complete_market=False, scope=replay.SCOPE, jobs=[dict(stage="frozen")] * 4)
        need(json.loads((dest / "complete.json").read_bytes()) == expected, "freeze")
        records = []
        for i in range(len(profiles)):
            job = dest / str(i)
            records.append(
                dict(
                    profile_sha256=sha256(profiles[i].read_bytes()).hexdigest(),
                    trace=trace(job),
                    frozen=json.loads((job / "frozen.json").read_bytes()),
                )
            )
        save(folder / "frozen.json", records)

    with TemporaryDirectory() as work:
        tmp = Path(work)
        denied = list(original(tmp))[-1]
        runs = {}
        for mode in ("audit", "plate", "control"):
            dest = tmp / mode
            result = invoke(binary, mode, [tmp / denied["profile"]], dest)
            job = dest / "0"
            files = sorted(p.name for p in job.iterdir())
            runs[mode] = dict(
                status=result.returncode,
                error=result.stderr.strip(),
                files=files,
                complete=(dest / "complete.json").exists(),
            )
            need(result.returncode == 1 and not runs[mode]["complete"], runs[mode])
            need(
                json.loads((job / "actor.json").read_bytes())["profile_sha256"] == denied["sha256"],
                mode,
            )
        save(
            folder / "rejected.json", dict(case=denied, trace=trace(tmp / "audit" / "0"), runs=runs)
        )


def collect(binary, folder):
    records = json.loads((folder / "frozen.json").read_bytes())
    denied = json.loads((folder / "rejected.json").read_bytes())
    with TemporaryDirectory() as work:
        tmp = Path(work)
        need(denied["case"] == list(original(tmp))[-1], "rejected profile")
        for record, case in zip(records, accepted(tmp), strict=True):
            f = record["frozen"]
            need(
                record["profile_sha256"] == case["sha256"]
                and f["seed"] == SEEDS["plate"]
                and f["groups"] == market.N
                and f["priority_model"] == "enrage"
                and len(f["predictions"]) == 5,
                case["profile"],
            )
    with patch.object(market, "generate", accepted):
        market.collect(binary, folder / "runs")


def repeat(binary, folder):
    with TemporaryDirectory() as work, patch.object(market, "generate", accepted):
        tmp = Path(work) / "repeated"
        market.collect(binary, tmp, schedule=market.ORDER[:2])
        for name in ("plate.json", "control.json"):
            need(
                (folder / "runs" / name).read_bytes() == (tmp / name).read_bytes(), "repeat " + name
            )
        with (folder / "runs/recheck.jsonl").open("xb") as f:
            f.write((tmp / "runs.jsonl").read_bytes())


if __name__ == "__main__":
    fn = {"freeze": freeze, "collect": collect, "repeat": repeat}[sys.argv[1]]
    fn(Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve())
