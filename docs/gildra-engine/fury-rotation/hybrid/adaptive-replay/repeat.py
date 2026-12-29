"""Additional process pairs in reverse and forward order, with hash checks."""

import csv
from hashlib import sha256
from math import isfinite
import json
from pathlib import Path
from statistics import median
import sys
import tempfile

from collect import HERE, collect

ORDER = ["adaptive", "fixed", "fixed", "adaptive"]


def initial(label):
    src = HERE / ("fixed" if label == "fixed" else "runs/equipped")
    with (src / "time.csv").open() as stream:
        (t,) = csv.DictReader(stream)
    raw = json.loads((src / "resources.jsonl").read_bytes())
    (file,) = src.glob("plate-*.json")
    if t["digest"] != sha256(file.read_bytes()).hexdigest():
        raise ValueError(label)
    return dict(label=label, time=t, raw=raw)


def record(path, fixed, adaptive):
    with path.open("x") as stream:
        for label in ORDER:
            with tempfile.TemporaryDirectory() as work:
                source = Path(work) / "trial"
                collect("fixed", fixed if label == "fixed" else adaptive, source)
                with (source / "time.csv").open() as f:
                    (t,) = csv.DictReader(f)
                raw = json.loads((source / "resources.jsonl").read_bytes())
                (file,) = source.glob("plate-*.json")
                if (
                    sha256(file.read_bytes()).hexdigest()
                    != initial(label)["time"]["digest"]
                ):
                    raise ValueError(label)
                print(
                    json.dumps(dict(label=label, time=t, raw=raw), sort_keys=True),
                    file=stream,
                    flush=True,
                )


def check(path):
    trials = [json.loads(line) for line in path.read_text().splitlines()]
    if [t["label"] for t in trials] != ORDER:
        raise ValueError("schedule")
    samples = {}
    for label in ("fixed", "adaptive"):
        baseline = initial(label)
        group = [baseline] + [row for row in trials if row["label"] == label]
        taken = []
        for trial in group:
            t = trial["time"]
            for field in ("run", "mode", "jobs", "resident", "digest"):
                if t[field] != baseline["time"][field]:
                    raise ValueError((label, field))
            if trial["raw"] != baseline["raw"]:
                raise ValueError((label, "inconsistent decisions or resource grants"))
            user, system = float(t["user_s"]), float(t["sys_s"])
            if not all(isfinite(x) and x >= 0 for x in (user, system)):
                raise ValueError((label, "cpu counters"))
            taken.append(
                [
                    float(t["wall_s"]),
                    user + system,
                    int(t["rss_kib"]) / 1024,
                ]
            )
            if not all(isfinite(x) and x > 0 for x in taken[-1]):
                raise ValueError((label, "invalid measurement"))
        samples[label] = list(map(median, zip(*taken)))
        for kind, values in zip(("wall_s", "cpu_s", "rss_MiB"), zip(*taken)):
            print(
                label,
                kind,
                f"{median(values):.3f} [{min(values):.3f}, {max(values):.3f}]",
            )
    for kind, old, new in zip(
        ("wall_s", "cpu_s"), samples["fixed"], samples["adaptive"]
    ):
        print(kind, "median saving percent", round(100 * (1 - new / old), 2))


if __name__ == "__main__":
    if len(sys.argv) == 4:
        record(
            Path(sys.argv[1]), Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve()
        )
    check(Path(sys.argv[1]))
