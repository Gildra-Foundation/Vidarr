"""Cross-check M87 physical receipts, bare allocations and external level estimates."""

import argparse
from collections import Counter
import csv
import json
from pathlib import Path

from .fury_allocations import decode
from .fury81_probe import changes
from .fury81_screen import PLANS
from .fury90_fast import FIELDS
from .fury90_market_join import compatible
from .fury90_market_levels import checked, legacy, request, tables, write_disputes

PROBE = "93c825a9476a255bf19e9e8369e4e78bfdd14fef788c93579b3350abdd761e1a"
LEVELS = "f103d38e2e07bb24429cd5ae1286af77adcb35574e766162e93bbcd16243fe6f"


def verify(change, original, result, raw, index):
    if change != original["change"] or change != result["change"]:
        raise ValueError("physical request mismatch")
    v = original["item"]
    item = result["item"]
    for field in (*FIELDS, "name", "encoded_item"):
        if v.get(field) != item.get(field):
            raise ValueError((index, field, "native mismatch"))
    model = decode(raw, index, change, "thane")
    row = raw.split()
    if row[3] == "fallback":
        reason = row[4].split("(")[0]
    elif v["item_class"] == 2 and not v.get("gildra_weapon"):
        if list(map(float, row[57:59])) != [0, 0] or model is not None:
            raise ValueError("unexpected hidden weapon")
        reason = "zeroWeapon"
    else:
        if not compatible(row, v):
            raise ValueError((index, "allocation mismatch"))
        start = 71 if v["item_class"] == 2 else 66
        spells = list(map(int, row[start:]))
        if (
            spells != v.get("gildra_item_spells_v1", [])
            or bool(spells) == v["gildra_no_item_effects"]
        ):
            raise ValueError("item spell mismatch")
        if spells:
            reason = "effects"
        elif change["slot"].startswith("trinket"):
            reason = "trinketName"
        else:
            reason = "static"
    if reason == "static":
        if (
            model is None
            or any(v.get(k) != value for k, value in model.items())
            or v.get("gildra_item_handlers_v1")
        ):
            raise ValueError("invalid static item")
    elif v != item:
        raise ValueError("incomplete fallback")
    return dict(request(change, v), route=reason)


def classify(row, columns, db):
    v = row["native"]
    levels = [row[k] for k in columns]
    if row["route"] in ("UnknownTuning", "OutOfRange"):
        return "unresolved"
    if set(levels) == {v["ilevel"]}:
        return "exact"
    if max(levels) > 266 and legacy(row, levels, db):
        return "curve92181"
    return "disputed"


def count(rows):
    groups = Counter()
    for r in rows:
        groups[r["route"]] += 1
        groups[r["status"]] += 1
    return dict(
        total=len(rows),
        **{
            k: groups[k]
            for k in (
                "static",
                "effects",
                "trinketName",
                "zeroWeapon",
                "UnsupportedConversion",
                "OutOfRange",
                "UnknownTuning",
                "exact",
                "curve92181",
                "disputed",
                "unresolved",
            )
        },
        noDrop=sum(r["drop"] is None for r in rows),
        disputedNoDrop=sum(
            r["drop"] is None and r["status"] == "disputed" for r in rows
        ),
        requiredAbove81=sum(r["native"]["required_level"] > 81 for r in rows),
        handlers=sum(bool(r["native"].get("gildra_item_handlers_v1")) for r in rows),
    )


def audit(root, source, folder, inputs):
    from .market_drop_check import BUILDS, replay

    plans = checked(folder / "plans.jsonl", PLANS)
    controls = json.loads(checked(folder / "levels.json", LEVELS))
    variants = changes(folder / "raw.jsonl")
    rows = [
        verify(change, original, result, raw, i)
        for i, (change, original, result, raw) in enumerate(
            zip(
                variants,
                map(json.loads, checked(source / "metadata.jsonl", PROBE).splitlines()),
                map(json.loads, (folder / "metadata.jsonl").read_bytes().splitlines()),
                (folder / "allocations.txt").read_text().splitlines(),
                strict=True,
            )
        )
    ]
    db = tables(inputs, root / "m70/simc/engine/dbc/generated/item_bonus.inc")
    columns = [replay(rows, inputs, *build) for build in BUILDS]
    by_change = {}
    for c, r in zip(variants, rows, strict=True):
        r["status"] = classify(r, columns, db)
        by_change[json.dumps(c)] = r
    for entry in controls:
        r = by_change[json.dumps(entry["change"])]
        if r["status"] != "exact" or entry["levels"] != [r[k] for k in columns]:
            raise ValueError("independent level check failed")
    summary = []
    disputes = []
    for market, plan in zip(
        map(json.loads, (folder / "raw.jsonl").read_bytes().splitlines()),
        map(json.loads, plans.splitlines()),
        strict=True,
    ):
        key = {k: market[k] for k in ("snapshot", "realm")}
        if any(plan[k] != v for k, v in key.items()):
            raise ValueError("mixed snapshots")
        batch = []
        for lot in market["admitted"]:
            r = by_change[json.dumps(lot["change"])]
            batch.append(r)
            if r["status"] in ("disputed", "unresolved"):
                disputes.append(
                    dict(
                        **key,
                        auction=lot["lot"][0],
                        variantKey=lot["key"],
                        item=r["item"],
                        status=r["status"],
                        route=r["route"],
                        drop=r["drop"],
                        tuning=r["tuning"],
                        required=r["native"]["required_level"],
                        native=r["native"]["ilevel"],
                        **{k: r[k] for k in columns},
                    )
                )
        summary.append(dict(**key, **count(batch), purchases=len(plan["rows"])))
    with (folder / "audit.csv").open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=summary[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(summary)
    write_disputes(folder / "disputes.csv.gz", disputes)
    print("variants", count(rows))
    print("lots", {k: sum(r[k] for r in summary) for k in list(summary[0])[2:]})
    print(
        "disputed max",
        max(max(r[k] for k in columns) for r in disputes if r["status"] == "disputed"),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "source", "folder", "inputs"):
        p.add_argument(name, type=Path)
    audit(**vars(p.parse_args()))
