"""Measure four complete profiles on the captured US 1151 head/chest market."""

from hashlib import sha256
import json
from os import getloadavg
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "conditional-races"))
import record_cli as runner
from record_cli import replay

RACES = ("orc", "troll")
N = 1024
TRIALS = {
    # Equal nominal depth for the initial verification and exhaustive control.
    "plate": ("plate", 634577, N),
    "control": ("control", 7458831, N),
    "deep_a": ("plate", 67600111, 4096),
    "deep_b": ("plate", 67600112, 4096),
}
ORDER = (
    ("plate", 8),
    ("control", 8),
    ("plate", 1),
    ("deep_a", 8),
    ("deep_b", 8),
    ("plate", 8),
    ("plate", 1),
    ("plate", 8),
    ("plate", 1),
)


def generate(folder):
    cases = replay.table(runner.ORIGINAL / "cases.csv")
    for level in ("81", "90"):
        (base,) = [r for r in cases if r["level"] == level and r["race"] == "human"]
        raw = (runner.ORIGINAL / base["profile"]).read_bytes()
        replay.require(sha256(raw).hexdigest() == base["sha256"], base["profile"])
        for race in RACES:
            name = f"Independent-{level}-{race}"
            path = folder / f"{name}.simc"
            data = raw.replace(
                f'warrior="Independent-{level}-human"'.encode(),
                f'warrior="{name}"'.encode(),
                1,
            )
            data = data.replace(b"race=human\n", f"race={race}\n".encode(), 1)
            path.write_bytes(data)
            yield dict(
                base, profile=path.name, race=race, sha256=sha256(data).hexdigest()
            )


def collect(binary, folder, schedule=ORDER):
    folder.mkdir()
    runner.generate = generate
    with (folder / "runs.jsonl").open("x") as log:
        for label, workers in schedule:
            mode, seed, groups = TRIALS[label]
            runner.SEEDS = {mode: seed}
            runner.SCHEDULE = [(mode, workers)]
            runner.GROUPS = runner.CONTROL = groups
            with TemporaryDirectory() as work:
                tmp = Path(work) / "run"
                start = getloadavg()
                runner.collect(binary, tmp)
                finish = getloadavg()
                data = (tmp / f"{mode}.json").read_bytes()
                dest = folder / f"{label}.json"
                if dest.exists():
                    replay.require(
                        data == dest.read_bytes(), f"worker-dependent results {label}"
                    )
                else:
                    dest.write_bytes(data)
                logline = json.loads((tmp / "runs.jsonl").read_bytes())
                print(
                    runner.encode(
                        dict(
                            label=label, load_before=start, load_after=finish, **logline
                        )
                    ),
                    file=log,
                    flush=True,
                )


if __name__ == "__main__":
    if sys.argv[3:] not in ([], ["--pair"]):
        raise SystemExit("market.py BINARY OUTPUT [--pair]")
    collect(
        Path(sys.argv[1]).resolve(),
        Path(sys.argv[2]),
        ORDER[:2] if sys.argv[3:] else ORDER,
    )
