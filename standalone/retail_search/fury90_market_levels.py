"""Audit M82 level risk; never replace the native item or grant equip requirements."""

import argparse
import csv
import gzip
from hashlib import sha256
import io
import json
from math import floor
from pathlib import Path
import re

from .fury90_market import RAW
from .fury90_market_join import METADATA
from .fury90_market_report import ELIGIBLE

RESTRICTIONS = "f4c56c652e6276305f7f106f84e810bcaaca7233c1a0619c75a315eaacdf9e4d"
BONUSES = "ed69cace2437abde94a7088cc60cb3144bf154fe79b85d7537c75805634b7985"


def checked(path, expected):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != expected:
        raise ValueError(f"unverified {path.name}")
    return raw.decode()


def tables(inputs, bonuses):
    from .market_drop_check import SCALING_SHA256

    source = checked(inputs / "item_scaling.inc", SCALING_SHA256)
    curves = {16520: [], 92181: []}
    for key, x, y in re.findall(
        r"\{\s*(16520|92181),\s*\d+,\s*(\d+)\.0+f,\s*(\d+)\.0+f,", source
    ):
        curves[int(key)].append((int(x), int(y)))

    def table(name):
        body = source.split("__item_" + name + "_data { {")[1].split("} };")[0]
        return {
            key: vals
            for key, *vals in (
                list(map(int, line.strip(" {},").split(",")))
                for line in body.splitlines()
                if line.strip()
            )
        }

    configs = table("scaling_config")
    offsets = table("offset_curve")
    base = {}
    for line in checked(bonuses, BONUSES).splitlines():
        if line.startswith("  {"):
            _, bonus, kind, value, *_ = map(int, line.strip(" {},").split(","))
            if kind in (49, 50, 51):
                base[bonus] = (kind, value)
    if (
        base[6657] != (50, 6656)
        or base[6656] != (51, 144)
        or configs[144] != [35, 0, 0, 0]
        or offsets[35] != [16520, -6]
    ):
        raise ValueError("unverified legacy level rule")
    return curves, configs, offsets, base


def interpolate(points, x):
    for (a, b), (c, d) in zip(points, points[1:]):
        if a <= x <= c:
            return floor(b + (x - a) * (d - b) / (c - a) + 0.5)
    raise ValueError("level outside pinned curve")


def legacy(row, values, db):
    # Restricted to legacy type 49 with no explicit drop, zero offset and
    # a confirmed pre-squish level from all three addon revisions.
    curves, configs, offsets, base = db
    matches = {base[b][1] for b in row["bonuses"] if b in base and base[b][0] == 49}
    if row["drop"] is not None or len(matches) != 1:
        return False
    offset, raw, _, era = configs[matches.pop()]
    return (
        era < 2
        and offsets[offset][1] == 0
        and set(values) == {raw}
        and interpolate(curves[92181], raw) == row["native"]["ilevel"]
    )


def underflow(row, db):
    v = row["native"]
    if row["bonuses"] not in ([6656], [6657]) or row["drop"] is None:
        return False
    tuning, cap = v["gildra_content_tuning_v1"]
    drop = min(cap, row["drop"]) if cap > 0 else row["drop"]
    signed = interpolate(db[0][16520], drop) - 6
    return tuning == row["tuning"] and signed <= 0 and v["ilevel"] == signed % (1 << 32)


def request(change, native=None):
    mods = {m["type"]: m["value"] for m in change["modifiers"]}
    return dict(
        item=change["itemId"],
        bonuses=change["bonusIds"],
        drop=mods.get(9),
        tuning=mods.get(28),
        native=native,
    )


def prepare(market, eligible, extra, meta):
    for other in (eligible, extra):
        if any(other[k] != market[k] for k in ("snapshot", "realm")):
            raise ValueError("cross-market input")
    counts = market["counts"]
    req = extra["requirements"]
    if (
        sum(extra["excluded"].values()) != counts["outsideGearCatalog"]
        or len(req) != counts["equip_requirements_unverified"]
        or not all(v["restrictions"][0] > 0 for v in req)
    ):
        raise ValueError("unaccounted catalog restriction")
    valid = {
        (v["key"], tuple(lot)) for v in eligible["candidates"] for lot in v["lots"]
    }
    rows = [
        dict(
            request(v["change"], meta[json.dumps(v["change"])]),
            eligible=(v["key"], tuple(v["lot"])) in valid,
            source=v,
        )
        for v in market["admitted"]
    ]
    all_rows = rows + [request(v) for v in req]
    return (
        dict(
            snapshot=market["snapshot"],
            realm=market["realm"],
            excluded=sum(extra["excluded"].values()),
            profession=len(req),
            maxProfession=0,
            underflow=0,
            maxUnderflowAddon=0,
            tuningGap=0,
            maxRejected=0,
            eligible=0,
            exact=0,
            curve92181=0,
            maxCurveNative=0,
            other=0,
            otherDropMissing=0,
            addonDrift=0,
            maxOtherNative=0,
            maxOtherAddon=0,
            maxNative=0,
            maxAddon=0,
        ),
        all_rows,
        eligible["counts"],
    )


def disputed_lot(record, row, columns):
    src = row["source"]
    auction, price, quantity = src["lot"]
    change = src["change"]
    return dict(
        snapshot=record["snapshot"],
        realm=record["realm"],
        auction=auction,
        variantKey=src["key"],
        itemId=row["item"],
        contextId=change["contextId"],
        bonusIds="/".join(map(str, row["bonuses"])),
        modifiers="/".join(f"{m['type']}={m['value']}" for m in change["modifiers"]),
        drop=row["drop"],
        tuning=row["tuning"],
        slots="/".join(src["slots"]),
        priceCopper=price,
        quantity=quantity,
        native=row["native"]["ilevel"],
        **{k: row[k] for k in columns},
    )


def write_disputes(path, lots):
    if len({(r["snapshot"], r["realm"], r["auction"]) for r in lots}) != len(lots):
        raise ValueError("duplicate disputed auction")
    with path.open("wb") as target, gzip.GzipFile(
        filename="", mode="wb", fileobj=target, mtime=0
    ) as compressed, io.TextIOWrapper(compressed, encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=lots[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(lots)


def measure(record, rows, counts, columns, db):
    disputes = []
    for row in rows:
        values = [row[k] for k in columns]
        high = max(values)
        v = row["native"]
        if not v:
            record["maxProfession"] = max(record["maxProfession"], high)
        elif not row["eligible"]:
            if v["quality"] != 0 or v["set_id"] or not v["gildra_no_item_effects"]:
                raise ValueError("review rejected equipment")
            if underflow(row, db):
                record["underflow"] += 1
                record["maxUnderflowAddon"] = max(record["maxUnderflowAddon"], high)
            elif (
                row["tuning"] == 6919
                and not v["content_tuning_known"]
                and set(values) == {v["ilevel"]}
            ):
                record["tuningGap"] += 1
            else:
                raise ValueError("unclassified native omission")
            record["maxRejected"] = max(record["maxRejected"], high)
        else:
            level = v["ilevel"]
            record["maxNative"] = max(record["maxNative"], level)
            record["maxAddon"] = max(record["maxAddon"], high)
            record["eligible"] += 1
            if set(values) == {level}:
                record["exact"] += 1
            elif high > 266 and legacy(row, values, db):
                record["curve92181"] += 1
                record["maxCurveNative"] = max(record["maxCurveNative"], level)
            else:
                disputes.append(disputed_lot(record, row, columns))
                record["otherDropMissing"] += row["drop"] is None
                record["addonDrift"] += len(set(values)) > 1
                record["maxOtherNative"] = max(record["maxOtherNative"], level)
                record["maxOtherAddon"] = max(record["maxOtherAddon"], high)
    record["other"] = len(disputes)
    if record["eligible"] != counts["eligible"] or record["underflow"] + record[
        "tuningGap"
    ] != counts.get("unresolved", 0):
        raise ValueError("missing lots")
    return record, disputes


def audit(folder, inputs, bonuses):
    from .market_drop_check import BUILDS, replay

    def records(name, digest):
        return map(json.loads, checked(folder / name, digest).splitlines())

    meta = {
        json.dumps(r["change"]): r["item"] for r in records("metadata.jsonl", METADATA)
    }
    db = tables(inputs, bonuses)
    batches = [
        prepare(m, e, x, meta)
        for m, e, x in zip(
            records("raw.jsonl", RAW),
            records("eligible.jsonl", ELIGIBLE),
            records("restrictions.jsonl", RESTRICTIONS),
            strict=True,
        )
    ]
    all_rows = [r for _, batch, _ in batches for r in batch]
    columns = [replay(all_rows, inputs, *b) for b in BUILDS]
    rows, disputes = zip(*(measure(*batch, columns, db) for batch in batches))
    write_disputes(
        folder / "level-disputes.csv.gz", [lot for group in disputes for lot in group]
    )
    with (folder / "level-risk.csv").open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(
        {
            k: (max if k.startswith("max") else sum)(row[k] for row in rows)
            for k in list(rows[0])[2:]
        }
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("inputs", type=Path)
    p.add_argument("bonuses", type=Path)
    audit(**vars(p.parse_args()))
