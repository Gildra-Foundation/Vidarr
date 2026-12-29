"""Freeze one US 3693 ranking before either independent DPS check."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "ancestral-queue"))
from queue_run import replay, runner, trace, save, need

replay.REALM = "3693"
replay.SEEDS = dict(plate=69383911, control=69678973)
JOB = f"{replay.SNAPSHOT}/{replay.REALM}/{replay.BUDGET}"
GROUPS = 1024


def profile(tmp):
    (base,) = [r for r in replay.table(runner.ORIGINAL / "cases.csv")
               if r["profile"] == "Independent-81-dwarf.simc"]
    raw = (runner.ORIGINAL / base["profile"]).read_bytes()
    need(sha256(raw).hexdigest() == base["sha256"] and base["kit"] == "eu81b", "source")
    data = raw.replace(b'warrior="Independent-81-dwarf"', b'warrior="Independent-81-maghar_orc"', 1)
    data = data.replace(b"race=dwarf\n", b"race=maghar_orc\n", 1)
    path = tmp / "Independent-81-maghar_orc.simc"
    path.write_bytes(data)
    return dict(base, race="maghar_orc", profile=path.name, sha256=sha256(data).hexdigest())


def collect(binary, out):
    out.mkdir()
    digest = sha256(binary.read_bytes()).hexdigest()
    with TemporaryDirectory() as work:
        tmp = Path(work)
        case = profile(tmp)
        for mode in ("audit", "plate", "control"):
            dest = tmp / mode
            seed = replay.SEEDS["control" if mode == "control" else "plate"]
            load = os.getloadavg()
            _, timing = runner.measure([
                binary, mode, runner.DATA, runner.FIX, tmp / case["profile"],
                "8", "1", str(seed), str(GROUPS), dest, "--memory-mib", "192", JOB,
            ])
            job = dest / "0"
            complete = json.loads((dest / "complete.json").read_bytes())
            row = {p.stem: json.loads(p.read_bytes()) for p in job.glob("*.json")}
            (row["summary"],) = complete["jobs"]
            if mode == "audit":
                row["trace"] = trace(job)
            save(out / f"{mode}.json", row)
            save(out / f"{mode}-timing.json", dict(timing, binary=digest, load=load, complete=complete))
            print(mode, timing, row["summary"], flush=True)
            if mode == "audit":
                print(row["frozen"], flush=True)
                need([r["index"] for r in row["frozen"]["predictions"]] == [29, 28, 43, 42, 14], "top5")


if __name__ == "__main__":
    collect(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
