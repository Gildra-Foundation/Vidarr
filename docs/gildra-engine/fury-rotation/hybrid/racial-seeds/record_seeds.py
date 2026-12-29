"""Measure one fixed upgrade on a schedule independent of the four-profile audit."""

from pathlib import Path
import gzip
import json
import sys
import tempfile

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent / "racial-queue"))
from market import generate, runner

SEEDS = tuple(72691063 + 1000003 * i for i in range(32))
GROUPS = 1024
WORKERS = 4


def orc(folder):
    for case in generate(folder):
        if case["level"] == "81" and case["race"] == "orc":
            yield case


def collect(binary, dest):
    dest.mkdir()
    runner.generate = orc
    runner.GROUPS = GROUPS
    runner.SCHEDULE = [("plate", WORKERS)]
    with (dest / "time.jsonl").open("x") as log, (dest / "forecasts.jsonl.gz").open(
        "xb"
    ) as file, gzip.GzipFile(filename="", fileobj=file, mode="wb", mtime=0) as raw:
        for seed in SEEDS:
            runner.SEEDS = {"plate": seed}
            with tempfile.TemporaryDirectory() as work:
                tmp = Path(work) / "data"
                runner.collect(binary, tmp)
                body = (tmp / "plate.json").read_bytes()
                (row,) = json.loads(body)
                if row["checked"]["seed"] != seed:
                    raise ValueError(seed)
                raw.write(body)
                print((tmp / "runs.jsonl").read_text().strip(), file=log, flush=True)


if __name__ == "__main__":
    collect(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))
