"""Only after both methods are frozen, compare with the repeated exhaustive run."""

import csv
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
from math import isfinite
from pathlib import Path
import sys

BASE = Path(__file__).resolve().parent.parent
PRIOR = BASE / "enrage-holdout/runs"
spec = spec_from_file_location("final_checks", BASE / "final-replay/check.py")
v = module_from_spec(spec)
spec.loader.exec_module(v)
need = v.need
methods = ["fixed", "enrage", "control", "enrage", "fixed", "fixed", "enrage"]
regions = {"eu": (192, 2912066017), "us": (384, 2912066018)}


def read(folder):
    samples = v.c.table(folder / "time.csv")
    need(len(samples) == 14, "process count")
    for t, (trial, model, region) in zip(
        samples,
        [(i, m, r) for i, m in enumerate(methods) for r in regions],
        strict=True,
    ):
        groups, seed = regions[region]
        path = folder / f"{model}-{region}.json"
        need(
            int(t["trial"]) == trial
            and t["method"] == model
            and t["region"] == region
            and int(t["groups"]) == groups
            and int(t["seed"]) == seed + (0 if model == "control" else 190000)
            and all(
                isfinite(float(t[k])) and float(t[k]) >= 0
                for k in ("wall_s", "user_s", "sys_s")
            )
            and float(t["wall_s"]) > 0
            and int(t["rss_kib"]) > 0
            and sha256(path.read_bytes()).hexdigest() == t["digest"],
            path,
        )
    return samples


def prices(model, region, actors, ref, order):
    rows = []
    for row, t, p in zip(actors, ref, order, strict=True):
        frozen = row["frozen"]
        expected = dict(
            t["frozen"],
            seed=regions[region][1] + 190000,
            predictions=[
                dict(
                    index=i,
                    lots=p["carts"][i][1],
                    price=p["carts"][i][0],
                    priority=p["scores"][i],
                )
                for i in p["order"][:5]
            ],
        )
        if model == "enrage":
            expected["priority_model"] = "enrage"
        need(
            p["profile"] == t["actor"]["profile_sha256"]
            and p["digest"] == t["audit"]["digest"],
            region,
        )
        need(
            t["control"]["seed"] == regions[region][1]
            and t["control"]["groups"] == v.N
            and t["audit"]["budget"] == 8000000,
            region,
        )
        # Reuse the comparison checker with the independently frozen order.
        # There is no earlier decision in this measurement.
        before = dict(
            actor=t["actor"], audit=t["audit"], summary=row["summary"], frozen=expected
        )
        result = v.evaluate(region, before, row, t)
        del result["unresolved_before"]
        final = row[result["stage"]]["ranking"]
        second = final[1]["vs_leader"]
        best = next(r for r in t["control"]["ranking"] if r["index"])
        purchase = next(r for r in final if r["index"])
        rows.append(
            dict(
                method=model,
                unique=frozen["unique"],
                **result,
                second=final[1]["index"],
                lead_dps=-second["delta_dps"],
                se_dps=second["se_dps"],
                picked=purchase["index"],
                purchase_control=best["index"],
                purchase_hit=int(best["index"] in p["order"][:5]),
            )
        )
    return rows


def verify(folder):
    samples = read(folder)
    results = []
    for i, region in enumerate(regions):
        v.N = regions[region][0]
        path = f"control-{region}.json"
        ref = json.loads((folder / path).read_bytes())
        need(ref == json.loads((PRIOR / path).read_bytes()), "control drift")
        for model, name in [("fixed", "fixed"), ("enrage", "chain")]:
            order = list(
                map(json.loads, (PRIOR / f"{name}.jsonl").read_bytes().splitlines())
            )[2 * i : 2 * i + 2]
            report = json.loads((folder / f"{model}-{region}.json").read_bytes())
            actors = report["actors"]
            need(report["complete"]["complete_market"] is False, region)
            v.resources(report["resources"], actors)
            for x, decision in zip(actors, report["complete"]["jobs"], strict=True):
                x["summary"] = decision
            results.extend(prices(model, region, actors, ref["actors"], order))
    return samples, results


def summary(samples, rows):
    print(
        "region method wall_median_s min_s max_s CPU_median_s peak_MiB wall_ratio cpu_ratio"
    )
    for region in regions:
        for method in ["control", "fixed", "enrage"]:
            values = v.timing(
                [t for t in samples if t["region"] == region and t["method"] == method]
            )
            if method == "control":
                control = values
            print(
                region,
                method,
                *(
                    f"{x:.4f}"
                    for x in (*values, control[0] / values[0], control[3] / values[3])
                ),
            )
    for method in ["fixed", "enrage"]:
        subset = [r for r in rows if r["method"] == method]
        print(method, "unique", sum(r["unique"] for r in subset))
        for key in ["unresolved", "hit", "purchase_hit", "match"]:
            print(key, sum(r[key] for r in subset))
        print(
            "mean and max abs pp",
            sum(r["mae_pp"] for r in subset) / len(subset),
            max(r["max_pp"] for r in subset),
        )


if __name__ == "__main__":
    samples, rows = verify(Path(sys.argv[1]))
    if len(sys.argv) > 2:
        summary(samples, rows)
    else:
        writer = csv.DictWriter(sys.stdout, rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
