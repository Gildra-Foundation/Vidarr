"""Separate purchase-order diagnostics from a fresh check for uncertain decisions."""

import csv
from hashlib import sha256
import json
from pathlib import Path
import sys
from depth import SEEDS, HERE, DEEP, REPLAY, inputs, c, r

FOLLOW = 8192
FRESH = (32551001, 32551002, 32551003)


def sources(folder):
    for i, seed in enumerate(SEEDS):
        src = folder / f"all-{i}"
        rows = json.loads((src / "plate-11.json").read_bytes())
        for j, row in enumerate(rows):
            yield i, j, row, folder / f"follow-{i}-{j}"


def run(exe, folder):
    for i, j, row, out in sources(folder):
        if not row["summary"]["unresolved"]:
            continue
        r.GROUPS = FOLLOW
        r.record(
            exe,
            out,
            profiles=[inputs.PROFILES[j]],
            series=lambda: [("plate", [11], 1)],
            seeds={"plate": FRESH[i]},
            memory_mib=192,
        )


def report(folder):
    _, control = c.read_runs(REPLAY / "precision")
    _, lots, classes = c.market()
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        "seed profile keep unresolved first_purchase control_purchase control_gain_pp control_other_pp loss_pp follow_seed follow_groups follow_dps_gain_pp follow_se_pp follow_unresolved follow_leader follow_wall_s follow_cpu_s follow_rss_kib".split()
    )
    for i, j, row, out in sources(folder):
        summary = row["summary"]
        pick = next(x for x in row[summary["stage"]]["ranking"] if x["index"])
        ref = control[j]
        purchases = [x for x in ref["control"]["ranking"] if x["index"]]
        best = purchases[0]
        other = next(x for x in purchases if x["index"] == pick["index"])
        loss = best["gain_pct"] - other["gain_pct"]
        extra = [""] * 9
        if summary["unresolved"]:
            raw = (out / "plate-11.json").read_bytes()
            (cost,) = c.table(out / "time.csv")
            (follow,) = json.loads(raw)
            c.require(
                sha256(raw).hexdigest() == cost["digest"]
                and cost["mode"] == "plate"
                and cost["jobs"] == "11"
                and cost["resident"] == "1",
                "cost",
            )
            c.verify(
                follow,
                ref,
                FOLLOW,
                lots,
                classes,
                inputs.CASES[j]["profile"],
                plate_seed=FRESH[i],
                control_groups=DEEP,
            )
            c.require(
                follow["actor"] == row["actor"]
                and follow["frozen"]["predictions"] == row["frozen"]["predictions"],
                "changed shortlist",
            )
            final = follow["summary"]
            score = follow[final["stage"]]
            leader = score["ranking"][0]
            extra = [
                FRESH[i],
                score["groups"],
                leader["gain_pct"],
                leader["se_pp"],
                int(final["unresolved"]),
                final["leader"],
                cost["wall_s"],
                float(cost["user_s"]) + float(cost["sys_s"]),
                cost["rss_kib"],
            ]
        writer.writerow(
            [
                SEEDS[i],
                inputs.CASES[j]["profile"],
                int(summary["no_purchase"]),
                int(summary["unresolved"]),
                pick["index"],
                best["index"],
                best["gain_pct"],
                other["gain_pct"],
                loss,
                *extra,
            ]
        )


if __name__ == "__main__":
    if len(sys.argv) > 1:
        run(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))
    else:
        report(HERE / "runs")
