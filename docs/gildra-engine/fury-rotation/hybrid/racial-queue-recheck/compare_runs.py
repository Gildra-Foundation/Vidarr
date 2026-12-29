"""Reconstruct the after data and compare each cart on the same random coordinates."""

import csv
from functools import partial
import json
from pathlib import Path
from statistics import mean
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from rerun_queue import OLD, ORDER, baseline, restore
import audit_market as audit


def ranking(case):
    return {row["index"]: row for row in case[case["summary"]["stage"]]["ranking"]}


def compare(label, before, after):
    a, b = ranking(before), ranking(after)
    if a.keys() != b.keys() or any(
        (a[i]["lots"], a[i]["price"]) != (b[i]["lots"], b[i]["price"]) for i in a
    ):
        raise ValueError(f"{label} cart mismatch")
    return dict(
        label=label,
        race=after["actor"]["race"],
        level=after["actor"]["level"],
        before=next(iter(a)),
        after=next(iter(b)),
        count=len(a),
        changed_dps=sum(a[i]["dps"] != b[i]["dps"] for i in a),
        changed_ids=" ".join(str(i) for i in sorted(a) if a[i]["dps"] != b[i]["dps"]),
        changed_gains=sum(a[i]["gain_pct"] != b[i]["gain_pct"] for i in a),
        moved=sum(i != j for i, j in zip(a, b, strict=True)),
        max_abs_dps=max(abs(a[i]["dps"] - b[i]["dps"]) for i in a),
        max_abs_pp=max(abs(a[i]["gain_pct"] - b[i]["gain_pct"]) for i in a),
    )


def report(root, out):
    with TemporaryDirectory() as work:
        folder = Path(work)
        restore(root, folder)
        # Reuse the original audit, changing only the number of repeated measurements.
        with patch.object(audit, "raw", partial(audit.raw, schedule=ORDER)):
            summary, intervals, logs = audit.audit(folder)
        rows = []
        for label, _ in ORDER:
            after = json.loads((folder / f"{label}.json").read_bytes())
            part = [
                compare(label, x, y)
                for x, y in zip(baseline(label), after, strict=True)
            ]
            print(
                label,
                "changed DPS",
                sum(x["changed_dps"] for x in part),
                "of",
                sum(x["count"] for x in part),
                "moved",
                sum(x["moved"] for x in part),
            )
            rows.extend(part)
        audit.write_csv(out / "effects.csv", rows)
        for key, data in (("summary", summary), ("intervals", intervals)):
            name = key + ".csv"
            audit.write_csv(folder / name, data)
            with (folder / name).open() as new, (OLD / name).open() as old:
                changed = [
                    x
                    for x, y in zip(
                        csv.DictReader(new), csv.DictReader(old), strict=True
                    )
                    if x != y
                ]
            print(name, "changed rows", len(changed))
            if changed:
                audit.write_csv(out / name, changed)
        for key in (
            "leader_match",
            "top5_purchase",
            "outside_contenders",
            "unresolved",
            "deep_unresolved",
        ):
            print(key, sum(x[key] for x in summary))
        print(
            "both deep leaders match control",
            sum(x["deep_a"] == x["deep_b"] == x["control_leader"] for x in summary),
        )
        for series in ("plate_control", "deep_a_b"):
            purchases = [x for x in intervals if x["series"] == series and x["index"]]
            errors = [abs(x["delta_pp"]) for x in purchases]
            print(
                series,
                len(errors),
                "MAE",
                round(mean(errors), 6),
                "max",
                round(max(errors), 6),
                "outside_95",
                sum(x["outside"] for x in purchases),
            )
        for log in logs:
            print(
                log["label"],
                "wall",
                log["wall_s"],
                "CPU",
                round(float(log["user_s"]) + float(log["sys_s"]), 5),
                "RSS MiB",
                round(log["max_rss_kib"] / 1024, 4),
            )


if __name__ == "__main__":
    report(Path(sys.argv[1]), Path(sys.argv[2]))
