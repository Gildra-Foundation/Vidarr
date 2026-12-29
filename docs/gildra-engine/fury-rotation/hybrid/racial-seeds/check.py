"""Audit stored paired estimates without treating an in-sample average as truth."""

import csv
import gzip
from hashlib import sha256
import json
from math import hypot, isfinite, isclose, sqrt
from pathlib import Path
from statistics import median, stdev, mean
import sys
from record_seeds import SEEDS, GROUPS, WORKERS

root = Path(__file__).resolve().parent


def need(ok, key):
    if not ok:
        raise ValueError(key)


def rows(path):
    ref = json.loads((root.parent / "racial-queue/runs/plate.json").read_bytes())[0]
    logs = (path / "time.jsonl").read_text().splitlines()
    with gzip.open(path / "forecasts.jsonl.gz", "rb") as f:
        for seed, raw, log in zip(SEEDS, f, logs, strict=True):
            (row,) = json.loads(raw)
            t = json.loads(log)
            need(
                sha256(raw).hexdigest() == t["digest"]
                and t["workers"] == WORKERS
                and t["mode"] == "plate",
                seed,
            )
            need(
                row["actor"] == ref["actor"]
                and row["audit"] == ref["audit"]
                and row["frozen"] == dict(ref["frozen"], seed=seed),
                seed,
            )
            check = row["checked"]
            need(check["groups"] == GROUPS and check["seed"] == seed, seed)
            ranking = check["ranking"]
            scores = {r["index"]: r for r in ranking}
            need(
                len(scores) == len(ranking) == 6
                and set(scores)
                == {0, *[p["index"] for p in ref["frozen"]["predictions"]]},
                seed,
            )
            need(
                ranking == sorted(ranking, key=lambda x: -x["dps"])
                and ranking[0]["index"] == row["summary"]["leader"],
                seed,
            )
            for x in ranking:
                need(
                    isfinite(x["dps"])
                    and x["dps"] > 0
                    and isfinite(x["se"])
                    and x["se"] > 0,
                    seed,
                )
                need(
                    isfinite(x["se_pp"])
                    and x["se_pp"] >= 0
                    and isclose(
                        x["gain_pct"],
                        100 * (x["dps"] / scores[0]["dps"] - 1),
                        abs_tol=1e-10,
                    ),
                    seed,
                )
            a, b = scores[0], scores[10]
            need(
                a["price"] == 0
                and b["lots"] == [1859362742, 0]
                and b["price"] == 7019900
                and b["se_pp"] > 0,
                seed,
            )
            yield dict(
                seed=seed,
                leader=ranking[0]["index"],
                uncertain=int(row["summary"]["unresolved"]),
                base=a["dps"],
                base_se=a["se"],
                item=b["dps"],
                item_se=b["se"],
                gain=b["gain_pct"],
                gain_se=b["se_pp"],
                wall=float(t["wall_s"]),
                cpu=float(t["user_s"]) + float(t["sys_s"]),
                rss_kib=int(t["max_rss_kib"]),
            )


def report(data):
    print(
        "trials",
        len(data),
        "wins",
        sum(x["leader"] == 10 for x in data),
        "unresolved",
        sum(x["uncertain"] for x in data),
    )
    for k in ["base", "item", "gain"]:
        v = [x[k] for x in data]
        se = [x[k + "_se"] for x in data]
        rms = sqrt(mean(y * y for y in se))
        z = [
            abs(v[i] - v[i - 1]) / hypot(se[i], se[i - 1])
            for i in range(1, len(data), 2)
        ]
        print(
            k,
            "min_mean_max",
            min(v),
            mean(v),
            max(v),
            "sd",
            stdev(v),
            "rms_se",
            rms,
            "ratio",
            stdev(v) / rms,
            "over_1.96",
            sum(x > 1.96 for x in z),
            "of",
            len(z),
            "max_z",
            max(z),
        )
    times = [x["wall"] for x in data]
    print(
        "wall_s",
        min(times),
        median(times),
        max(times),
        "median_cpu_s",
        median(x["cpu"] for x in data),
        "max_mib",
        max(x["rss_kib"] for x in data) / 1024,
    )


if __name__ == "__main__":
    data = list(rows(Path(sys.argv[1]) if len(sys.argv) > 1 else root / "runs"))
    if len(sys.argv) > 2:
        out = csv.DictWriter(sys.stdout, data[0], lineterminator="\n")
        out.writeheader()
        out.writerows(data)
    else:
        report(data)
