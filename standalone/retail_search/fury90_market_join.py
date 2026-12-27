"""Audit whether the M69 Fury stat rows are valid on the archived Slayer."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from .fury90_import import archive
from .fury90_market import changes
from .market_equipment import FIXTURES, fetch

CATALOG = {
    "eu-20261225-0622": "1041d66ed19883c14496f3780323a36026d1369a001170683cd7f785f55430c1",
    "us-20261225-0018": "3d990b7f5166103d0190ca9aa15ce680abc8ee6f47a0e6ca933da3aacd018f08",
}
ANSWERS = "5b5307b36acb8b5a08fe4486486538b227bc5e3c059cbe7f47ea2b4aa0881232"
METADATA = "892d2fa9bb42e7fa23f6ed556658b2022d8a1f663793eab213dbf18d908eddc8"


def owned(verify):
    raw = (FIXTURES / "fury90-equipment.json").read_bytes()
    if (
        sha256(raw).hexdigest()
        != "443e44decb19eb508ca52bd1fc13021574c3fc141ce9d8d8babf1fafc541ba5a"
    ):
        raise ValueError("unverified equipment limits")
    fixture = json.loads(raw)
    items = archive()[1]
    ids = {v["item"]["id"] for v in items.values()}
    if set(map(int, fixture["limits"])) != ids:
        raise ValueError("owned item set changed")
    if verify:
        sources, data = fetch(ids)
        limits = {str(i): [*data["Item"][i], *data["ItemSparse"][i]] for i in ids}
        if dict(sources=sources, limits=limits) != fixture:
            raise ValueError("DB2 changed")
    return {
        v["slot"]["type"]: [v["item"]["id"], v["level"]["value"]]
        for v in items.values()
    }


def checked_rows(root):
    catalog = {}
    for snapshot, expected in CATALOG.items():
        raw = (root / f"m49/catalog/{snapshot}.fury-warrior.input.json").read_bytes()
        if sha256(raw).hexdigest() != expected:
            raise ValueError("unknown variant catalog")
        for v in json.loads(raw)["variants"]:
            catalog[snapshot, v["key"]] = v["change"]
    rows = {}
    h = sha256()
    with (root / "m69/answers.txt").open("rb") as f:
        for line in f:
            h.update(line)
            if line.startswith(b"72 "):
                row = line.decode().split()
                key = (row[1].removesuffix(".fury-warrior"), row[2])
                if key in rows:
                    raise ValueError("duplicate answer")
                rows[key] = row
    if h.hexdigest() != ANSWERS or rows.keys() != catalog.keys():
        raise ValueError("unverified M69 answers")
    return catalog, rows


def compatible(row, v):
    fields = (
        "ilevel",
        "required_level",
        "quality",
        "item_class",
        "item_subclass",
        "inventory_type",
        "socket_bonus_id",
    )
    if (
        list(map(int, row[4:11])) != [v[k] for k in fields]
        or list(map(int, row[11:57])) != v["gildra_applied_stats_v1"]
    ):
        return False
    j = 57
    if v["item_class"] == 2:
        if "gildra_weapon" not in v:
            return False
        j = 62
        weapon = v["gildra_weapon"]
        if list(map(float, row[57:60] + [row[61]])) != [
            weapon[k] for k in ("minDamage", "maxDamage", "speedSeconds", "dps")
        ]:
            return False
    # Native socket indices → GemType masks, restricted to this pinned intake.
    masks = [{0: 0, 1: 1, 6: 32, 7: 14, 24: 1 << 24}[c] for c in v["socket_colors"]]
    constraints = [
        v[k]
        for k in (
            "unique_equipped",
            "set_id",
            "required_profession_id",
            "required_profession_rank",
        )
    ]
    return row[j] == "gear" and list(map(int, row[j + 1 : j + 9])) == [
        *constraints,
        *masks,
        sum(bool(m) for m in masks),
    ]


def join(root, folder, verify=False):
    catalog, rows = checked_rows(root)
    raw = (folder / "metadata.jsonl").read_bytes()
    if sha256(raw).hexdigest() != METADATA:
        raise ValueError("unexpected native probe")
    metadata = {}
    for key, entry in zip(
        changes(folder), map(json.loads, raw.splitlines()), strict=True
    ):
        if entry["change"] != key:
            raise ValueError("native response order")
        metadata[json.dumps(key)] = entry["item"]
    links = {}
    for market in map(json.loads, (folder / "raw.jsonl").read_bytes().splitlines()):
        snapshot = market["snapshot"]
        if snapshot not in CATALOG:
            continue
        by_key = links.setdefault(snapshot, {})
        for row in market["admitted"]:
            key = snapshot, row["key"]
            if key not in rows:
                continue
            change = row["change"]
            if dict(change, bonusIds=sorted(change["bonusIds"])) != catalog[key]:
                raise ValueError("physical variant changed")
            if rows[key][3] == "stats":
                v = metadata[json.dumps(row["change"])]
                by_key[row["key"]] = [compatible(rows[key], v), change == catalog[key]]
    output = dict(owned=owned(verify), links=links)
    (folder / "links.json").write_text(
        json.dumps(output, separators=(",", ":"), sort_keys=True) + "\n"
    )
    print({k: (len(v), sum(x[0] for x in v.values())) for k, v in links.items()})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("--verify", action="store_true")
    join(**vars(p.parse_args()))
