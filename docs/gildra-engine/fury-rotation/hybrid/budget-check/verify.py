"""Independently account for each local ID, budget and outside challenger."""

from csv import DictWriter
import gzip
from hashlib import sha256
from pathlib import Path
import json
from statistics import mean
import sys
import run

ROOT = run.HERE.parent
sys.path.insert(0, str(ROOT / "direct-tolerance"))
from analyze import load, evaluate, advance, require

sys.path.insert(0, str(ROOT / "party-market"))
import check as market

NAMES = market.NAMES


def inspect(first, short, full, j, key):
    for obj, mode in [(first, "audit"), (short, "plate"), (full, "control")]:
        require(first["actor"] == obj["actor"] and first["audit"] == obj["audit"], key)
        require(
            obj["frozen"]
            == dict(first["frozen"], seed=run.SEEDS[mode], groups=run.GROUPS[mode]),
            "forecast",
        )
    a = first["audit"]
    require(first["summary"] == {"stage": "frozen"}, "audit result")
    require("contrasts" in short["checked"], key)
    trace = market.inventory("party-intake/rows.csv")
    k = (a["snapshot"], str(a["realm"]), market.WEARERS[j])
    trace[k] = dict(
        trace[k],
        variants=a["audit"]["distinct_inputs"],
        **{
            name: a["audit"]["reasons"].get(name, 0)
            for name in ("head", "chest", "required_level")
        }
    )
    settings = dict(profiles=run.series.PROFILES, seeds=run.SEEDS)
    ranked = market.verify_row(
        short, key, j, "plate", trace, {k: first["frozen"]}, **settings
    )
    all_rows = market.verify_row(
        full,
        key,
        j,
        "control",
        trace,
        {k: first["frozen"]},
        **settings,
        groups=run.GROUPS["control"]
    )
    reference = {r["index"]: r for r in all_rows}
    ids = [r["index"] for r in first["frozen"]["predictions"]]
    carts = {i: (reference[i]["lots"], reference[i]["price"]) for i in [0, *ids]}
    require(all(x["price"] <= a["budget"] for x in all_rows), "price")
    require(
        all(
            len(x["lots"]) == 2
            and all(type(y) is int and y >= 0 for y in x["lots"])
            and x["lots"][0] != x["lots"][1]
            and type(x["price"]) is int
            and x["price"] > 0
            for x in all_rows
            if x["index"]
        ),
        "missing purchase",
    )
    seed = run.SEEDS["plate"]
    groups = run.GROUPS["plate"]
    checked = evaluate(short["checked"], seed, groups, carts)
    again = checked.upper_pp >= 0
    require(again == ("refined" in short), "refine")
    if again:
        evaluate(short["refined"], advance(seed, groups), 4 * groups, carts)
    best = next(x["index"] for x in all_rows if x["index"])
    actual = all_rows[0]["index"]
    selected = ranked[0]["index"]
    alternate = selected if checked.upper_pp >= 0.01 else checked.winner
    outside = [x for x in all_rows if x["index"] not in carts]
    errors = [
        abs(x["gain_pct"] - reference[x["index"]]["gain_pct"])
        for x in ranked
        if x["index"]
    ]
    require(len(errors) == 5 and len(outside) == len(all_rows) - 6, "offer count")
    return dict(
        snapshot=a["snapshot"],
        realm=a["realm"],
        gold=a["budget"] // 10000,
        actor=NAMES[j],
        rows=len(all_rows),
        outside=len(outside),
        best_outside_pp=outside[0]["gain_pct"] if outside else "",
        upper_pp=checked.upper_pp,
        refined=int(again),
        refine_001=int(checked.upper_pp >= 0.01),
        close=int(short["summary"]["unresolved"]),
        initial=checked.winner,
        strict=selected,
        tolerance_001=alternate,
        control=actual,
        control_contenders=sum(x["contender"] for x in all_rows),
        best_purchase=best,
        best_position=1 + ids.index(best) if best in ids else 0,
        mae_pp=mean(errors),
        max_pp=max(errors),
        missed_pp=reference[actual]["gain_pct"] - reference[selected]["gain_pct"],
        missed_001_pp=reference[actual]["gain_pct"] - reference[alternate]["gain_pct"],
    )


def validate_buyouts(rows, stock):
    for entry in rows:
        cost = 0
        for lot in entry["lots"]:
            if lot == 0:
                continue
            require(lot in stock, "absent lot")
            price, qty = stock[lot]
            require(price and price > 0 and qty >= 1, "unavailable")
            cost += price
        require(cost == entry["price"], "wrong total")


def check_archives(scout, chosen, control):
    total = 0
    for pos, k in enumerate(chosen):
        a = scout[k * 3]["audit"]
        raw = gzip.decompress(
            (run.r.FIX / a["snapshot"] / (str(a["realm"]) + ".json.gz")).read_bytes()
        )
        auctions = json.loads(raw)["auctions"]
        digest = sha256(raw).hexdigest()
        stock = {x["id"]: (x.get("buyout"), x.get("quantity", 0)) for x in auctions}
        require(len(stock) == len(auctions), "duplicate lot")
        total += len(stock)
        for obj in control[3 * pos : 3 * pos + 3]:
            require(
                obj["audit"]["digest"] == digest and obj["audit"]["rows"] == len(stock),
                "source",
            )
            validate_buyouts(obj["control"]["ranking"], stock)
    print("verified source rows", total)


def audit(folder, out):
    scout, plate, control = [
        load(folder / name, prefix + "-*.json")
        for name, prefix in [
            ("scout", "audit"),
            ("plate", "plate"),
            ("control", "control"),
        ]
    ]
    chosen = run.choose(scout)
    require(len(chosen) == 6 and len(plate) == len(control) == 18, "coverage")
    market.JOBS[:] = [run.job(*run.CASES[i]) for i in chosen]
    rows = []
    for i, (s, c) in enumerate(zip(plate, control, strict=True)):
        j = i % 3
        k = i // 3
        rows.append(inspect(scout[3 * chosen[k] + j], s, c, j, k))
    check_archives(scout, chosen, control)
    with out.open("w") as f:
        writer = DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    for name in [*NAMES, "all"]:
        subset = [r for r in rows if name == "all" or r["actor"] == name]

        def count(field):
            return sum(r[field] for r in subset)

        print(
            name,
            "jobs",
            len(subset),
            "rows",
            count("rows"),
            "outside",
            count("outside"),
            "top5",
            sum(r["best_position"] > 0 for r in subset),
            "buy",
            sum(r["control"] != 0 for r in subset),
            "close_control",
            sum(r["control_contenders"] > 1 for r in subset),
            "refined",
            count("refined"),
            "at_001",
            count("refine_001"),
            "close",
            count("close"),
            "same",
            sum(r["strict"] == r["control"] for r in subset),
            "same_001",
            sum(r["tolerance_001"] == r["control"] for r in subset),
            "mae_pp",
            round(mean(r["mae_pp"] for r in subset), 6),
            "max_pp",
            round(max(r["max_pp"] for r in subset), 6),
            "max_loss_pp",
            round(max(r["missed_pp"] for r in subset), 6),
        )


if __name__ == "__main__":
    audit(Path(sys.argv[1]), Path(sys.argv[2]))
