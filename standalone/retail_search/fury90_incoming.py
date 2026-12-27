"""M94. Check incoming jewelry and enhancement receipts on the archived Slayer."""

import csv
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
from types import SimpleNamespace

from .fury81_probe import command
from .fury90_gems import offers, quote
from .fury90_gems_probe import probe
from .fury90_import import SLOTS
from .fury90_screen import changes, check_gear, fields, profile
from .fury_build import Native


def incoming(control):
    parts = control["parts"]
    bare = {p["slot"]: command(p["change"], SLOTS[p["slot"]]) for p in parts}
    if len(bare) != len(parts) or len({p["auction"] for p in parts}) != len(parts):
        raise ValueError("duplicate lot or slot")
    selected = []
    for p in parts:
        for record in p["enhancements"]:
            (v,) = offers({"entries": [record]})
            if v.slot != p["slot"]:
                raise ValueError("different target")
            selected.append(v)
    cost = sum(p["price"] for p in parts)
    choice = quote(selected, spent=cost)
    if cost != control["cost"] or cost + choice.cost != control["total"]:
        raise ValueError("wrong receipt price")
    enhanced = bare.copy()
    for v in choice.selected:
        enhanced[v.slot] += f",{v.kind}_id={v.id}"
    return tuple(bare.values()), tuple(enhanced.values()), choice


def verify(base, actual, choice):
    """Match every field. Native places gem_id before source=local."""
    expected = deepcopy(base)
    for v in choice.selected:
        item = expected[SLOTS[v.slot]]
        # M70 report_json.cpp:482-553 emits the suffix proof inside the
        # empty-host scaling proof. A scroll suppresses both reports.
        suffix = item.pop("gildra_suffix_program_v1", None)
        if suffix is not None and (
            "gildra_scaling_inputs_v1" not in item
            or len(suffix) != 19
            or suffix[1::6] != [2, 2, 5]
            or not 1 <= suffix[0] <= 500
            or fields(item["encoded_item"]).get("bonus_id") != [suffix[0]]
        ):
            raise ValueError("unverified suffix certificate")
        item.pop("gildra_crafted_symmetry_v1", None)
        item.pop("gildra_scaling_inputs_v1", None)
        item["encoded_item"] += f",{v.kind}_id={v.id}"
        stats = item["gildra_applied_stats_v1"]
        stats[0] += v.strength
        for i, rating in enumerate(v.ratings, 27):
            stats[i] += rating
    for v in choice.selected:
        slot = SLOTS[v.slot]
        encoded = actual[slot]["encoded_item"]
        if fields(encoded) != fields(expected[slot]["encoded_item"]):
            raise ValueError("unexpected enhancement")
        expected[slot]["encoded_item"] = encoded
    if actual != expected:
        raise ValueError(f"unverified equipment change: {choice.parts}")


def native(root, folder, controls):
    binary = Native.ENCHANTS.executable(root)
    Native.ENCHANTS.verify(binary)
    actor = profile()
    commands = {(): None}
    for control in controls:
        for key in incoming(control)[:2]:
            commands[key] = None
    requests = [SimpleNamespace(commands=k) for k in commands]
    for i in range(0, len(requests), 48):
        page = requests[i : i + 48]
        for c, gear in zip(page, probe(binary, folder, actor, page), strict=True):
            commands[c.commands] = gear
    for control in controls:
        bare, enhanced, choice = incoming(control)
        for key in (bare, enhanced):
            gear = commands[key]
            check_gear(gear, changes(key, actor[1]), commands[()])
            for p in control["parts"]:
                if gear[SLOTS[p["slot"]]]["ilevel"] != p["level"]:
                    raise ValueError("changed item level")
        verify(commands[bare], commands[enhanced], choice)
    return len(commands)


def summary(row):
    counts = dict(row["coverage"], **row["gaps"])
    for c in row["controls"]:
        _, _, choice = incoming(c)
        stepped = any(
            x["quotedCopper"] != x["quantity"] * v.units[0]
            for x in c["consumables"]
            for v in choice.selected
            if v.item == x["itemId"]
        )
        yield {
            "snapshot": row["snapshot"],
            "realm": row["realm"],
            "mode": c["mode"],
            "lots": "/".join(str(p["auction"]) for p in c["parts"]),
            "levels": "/".join(str(p["level"]) for p in c["parts"]),
            "consumables": "/".join(
                f'{x["itemId"]}x{x["quantity"]}' for x in c["consumables"]
            ),
            "itemsCopper": c["cost"],
            "enhancementsCopper": choice.cost,
            "totalCopper": c["total"],
            "step": int(stepped),
            "strength": choice.strength,
            "ratings27to30": "/".join(map(str, choice.ratings)),
            **counts,
        }


def run(root, output):
    folder = root / "m94/incoming"
    data = (folder / "incoming.jsonl").read_bytes()
    if (
        sha256(data).hexdigest()
        != "f6a97ec553295ec7c2b43d39249cfabc4a605057d53357c40b2cf2c7683627c0"
    ):
        raise ValueError("unverified incoming jewelry receipts")
    rows = list(map(json.loads, data.splitlines()))
    controls = [c for row in rows for c in row["controls"]]
    n = native(root, folder, controls)
    result = [record for row in rows for record in summary(row)]
    columns = dict.fromkeys(k for record in result for k in record)
    with output.open("w", newline="") as stream:
        writer = csv.DictWriter(
            stream, fieldnames=columns, restval=0, lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(result)
    print(sha256(data).hexdigest(), len(rows), len(controls), n)


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))
