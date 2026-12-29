"""Measure two standalone priority binaries in fresh Linux processes."""

import csv
from hashlib import sha256
from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path.cwd()))
from measure_hybrid_scaling import measure


def run(folder):
    cases = [
        (mode, race, model, n)
        for model in ["static", "enrage"]
        for race in ["orc", "troll"]
        for n in [1, 4]
        for mode in (
            ["base", "reuse", "fresh"] if model == "enrage" else ["base", "reuse"]
        )
    ]
    records = []
    raw = {}
    for trial in range(5):
        for mode, race, model, n in cases[trial:] + cases[:trial]:
            label = race + ("_base" if mode == "base" else "")
            path = folder / ("fresh" if mode == "fresh" else "reuse")
            data, usage = measure([str(path), str(n), label, model])
            key = model + "_" + label
            if data != raw.setdefault(key, data):
                raise ValueError(f"{key} changed with {n} workers on {mode}")
            records.append(
                dict(
                    trial=trial + 1,
                    mode=mode,
                    race=race,
                    model=model,
                    workers=n,
                    **usage,
                    sha256=sha256(data).hexdigest(),
                )
            )
    scores = {}
    for key, data in raw.items():
        rows = csv.DictReader(data.decode().splitlines(), delimiter="\t")
        for r in rows:
            k = (r["control"], r["branch"], int(r["row"]))
            if key in scores.setdefault(k, {}):
                raise ValueError(f"duplicate {k}")
            scores[k][key] = r["score"]
    if len(scores) != 768:
        raise ValueError("incomplete")
    with (folder / "scores.tsv").open("x") as out:
        print("control", "branch", "row", *raw, sep="\t", file=out)
        for k, values in scores.items():
            for key in raw:
                if not key.endswith("_base") and float(values[key]) <= float(
                    values[key + "_base"]
                ):
                    raise ValueError(f"no benefit for {k} on {key}")
            print(*k, *(values[key] for key in raw), sep="\t", file=out)
    with (folder / "times.csv").open("x") as out:
        writer = csv.DictWriter(out, list(records[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)
    print("mode race model workers min_ms median_ms max_ms median_cpu_ms max_rss_kib")
    for mode, race, model, n in cases:
        rows = [
            r
            for r in records
            if (r["mode"], r["race"], r["model"], r["workers"])
            == (mode, race, model, n)
        ]
        times = [float(r["wall_s"]) * 1000 for r in rows]
        cpu = [1000 * (float(r["user_s"]) + float(r["sys_s"])) for r in rows]
        print(
            mode,
            race,
            model,
            n,
            *(f"{v:.2f}" for v in (min(times), median(times), max(times), median(cpu))),
            max(r["max_rss_kib"] for r in rows),
        )


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve())
