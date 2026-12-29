"""Reconcile purchases before and after timing fixes, keeping local IDs."""

import csv
from pathlib import Path
import sys
import json
from statistics import mean

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "market-retry"
sys.path.insert(0, str(BASE))
from verify import result, cases, require, v, check


def prior(folder, name, mode):
    if folder is None:
        source = (HERE.parent / "direct-market" if mode == "plate" else BASE) / "runs"
    else:
        source = folder
    return json.loads(next((source / name).glob(mode + "-*.json")).read_bytes())


def compare(root, prev, out):
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(
        "case mode job actor phase count changed_dps max_dps max_pp old_id new_id".split()
    )
    trace = check.inventory("party-intake/rows.csv")
    work = []
    for name, case, _ in cases():
        caps = check.inventory("party-prepared/markets.csv")
        if name == "equipped":
            sizes = check.inventory("equipped-budget/bounds.csv")
            for key in caps:
                caps[key]["unique"] = sizes[key]["changed"]
        idx = case.CONTROLS[0]
        for mode, suffix, key in [
            ("plate", "", "+".join(map(str, range(14)))),
            ("control", "-control", str(idx)),
        ]:
            old = prior(prev, name + suffix, mode)
            raw = result(root / (name + suffix), key, mode)
            for i, (p, q) in enumerate(zip(old, raw, strict=True)):
                j = i % 3
                job = i // 3 if mode == "plate" else idx
                for field in ("actor", "audit", "frozen"):
                    require(p[field] == q[field], field)
                if name == "equipped":
                    v.owned(q["actor"], j)
                check.verify_row(
                    q,
                    job,
                    j,
                    mode,
                    trace,
                    caps,
                    profiles=case.PROFILES,
                    seeds=case.SEEDS,
                )
                for phase in ("control", "checked", "refined"):
                    if phase not in p or phase not in q:
                        continue
                    a = p[phase]["ranking"]
                    b = q[phase]["ranking"]
                    left = {x["index"]: x for x in a}
                    require(left.keys() == {x["index"] for x in b}, "coverage")
                    delta = []
                    gains = []
                    for row in b:
                        model = left[row["index"]]
                        require(
                            all(model[f] == row[f] for f in ("lots", "price")), "offer"
                        )
                        delta.append(abs(row["dps"] - model["dps"]))
                        gains.append(abs(row["gain_pct"] - model["gain_pct"]))
                    changed = sum(x != 0 for x in delta)
                    work.append(
                        (name, mode, j, len(b), changed, max(delta), max(gains))
                    )
                    writer.writerow(
                        [
                            name,
                            mode,
                            job,
                            check.NAMES[j],
                            phase,
                            len(b),
                            changed,
                            max(delta),
                            max(gains),
                            a[0]["index"],
                            b[0]["index"],
                        ]
                    )
            if mode == "plate":
                plate = raw
                print(
                    name,
                    "same",
                    sum(
                        o["summary"]["leader"] == r["summary"]["leader"]
                        for o, r in zip(old, raw, strict=True)
                    ),
                    "refined",
                    sum("refined" in r for r in raw),
                    "unresolved",
                    sum(r["summary"]["unresolved"] for r in raw),
                    "stage_changes",
                    sum(
                        o["summary"]["stage"] != r["summary"]["stage"]
                        for o, r in zip(old, raw, strict=True)
                    ),
                )
            else:
                errors = []
                hits = wins = outside = total = 0
                for j, q in enumerate(raw):
                    p = plate[3 * idx + j]
                    require(
                        p["actor"] == q["actor"]
                        and p["audit"] == q["audit"]
                        and p["frozen"] == dict(q["frozen"], seed=case.SEEDS["plate"]),
                        "origin",
                    )
                    ranked = p[p["summary"]["stage"]]["ranking"]
                    rows = q["control"]["ranking"]
                    lookup = {x["index"]: x for x in rows}
                    ids = {x["index"] for x in ranked}
                    require(
                        all(
                            lookup[x["index"]][k] == x[k]
                            for x in ranked
                            for k in ("lots", "price")
                        ),
                        "ID",
                    )
                    hits += next(x["index"] for x in rows if x["index"]) in ids
                    wins += ranked[0]["index"] == rows[0]["index"]
                    total += len(rows)
                    outside += len(lookup.keys() - ids)
                    errors.extend(
                        abs(x["gain_pct"] - lookup[x["index"]]["gain_pct"])
                        for x in ranked
                        if x["index"]
                    )
                print(
                    name,
                    "full",
                    total,
                    "outside",
                    outside,
                    "top5",
                    hits,
                    "wins",
                    wins,
                    "purchases",
                    len(errors),
                    "mae_pp",
                    round(mean(errors), 6),
                    "max_pp",
                    round(max(errors), 6),
                )
    for j in range(3):
        part = [r for r in work if r[2] == j]
        print(
            check.NAMES[j],
            "changed",
            sum(r[4] for r in part),
            "of",
            sum(r[3] for r in part),
            "max_dps",
            round(max(r[5] for r in part), 6),
            "max_pp",
            round(max(r[6] for r in part), 6),
        )


if __name__ == "__main__":
    with Path(sys.argv[2]).open("w") as out:
        compare(
            Path(sys.argv[1]), Path(sys.argv[3]) if len(sys.argv) > 3 else None, out
        )
