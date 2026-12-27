"""Build diagnostics for the M52 Fury control with rage_search --plate-stats.

The market resolver handles legality. This adapter supplies the selected bare
variants, both weapon rolls, and actual plate IDs to the Slayer rotation. It
does not model trinket/weapon procs, consumables other than the two oils, or
legacy sets. Always verify finalists with SimC.
"""

import argparse
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path

from .market_owned import actors

PLATE = ("HEAD", "SHOULDER", "CHEST", "WRIST", "HANDS", "WAIST", "LEGS", "FEET")
HANDS = ("MAIN_HAND", "OFF_HAND")
# Thalassian Phoenix Oil 8052, same capped coefficient as market_rank::apply_oil.
OIL = round(33.63146077 * 0.4757)


def control():
    (actor,) = [a for a in actors() if a["id"] == 72]
    raw = json.dumps(actor, sort_keys=True, separators=(",", ":")).encode()
    if hashlib.sha256(raw).hexdigest() != (
        "a5f795a8a1356b7a7f7b27628520e70fa83aba941b675aa1717996e787c8a6ef"
    ):
        raise ValueError("unreviewed M52 Fury race, build or equipment")
    return actor


def profile():
    # The synthetic control has no Omnium selection or MID2 enhancements.
    return (
        'warrior="DpsControl"\nspec=fury\nlevel=90\nrace=dwarf\n'
        f'talents={control()["talents"]}\n'
    )


@dataclass(frozen=True)
class Item:
    ident: int
    strength: int
    ratings: tuple
    armor: int
    weapon: tuple


def parse(row, ident, *, coated):
    if row[3] != "stats" or int(row[4]) <= 0 or ident <= 0:
        raise ValueError("missing Fury stats")
    # appliedStatsV1 already includes the native socket bonus. Socket masks
    # describe empty sockets and never imply additional gem ratings.
    stats = tuple(map(int, row[11:57]))
    weapon = ()
    offset = 57
    ratings = list(stats[27:31])
    if row[7] == "2":
        lo, hi, seconds, _, dps = map(float, row[57:62])
        if not (0 <= lo <= hi and seconds > 0 and dps > 0) or not all(
            map(math.isfinite, (hi, seconds, dps))
        ):
            raise ValueError("invalid Fury weapon")
        weapon = (dps, round(seconds * 1000), (lo + hi) / 2)
        offset += 5
        if not coated:
            ratings[0] += OIL
            ratings[1] += OIL
    if row[offset] != "gear":
        raise ValueError("invalid gear layout")
    colors = list(map(int, row[offset + 5 : offset + 8]))
    if sum(bool(c) for c in colors) != int(row[offset + 8]):
        raise ValueError("inconsistent empty sockets")
    return Item(ident, stats[0], tuple(ratings), stats[36], weapon)


def _owned(path):
    equipment = control()["equipment"]
    ids = {x["slot"]["type"]: x["item"]["id"] for x in equipment}
    with path.with_name("owned.txt").open() as f:
        rows = [line.split()[2:] for line in f if line.startswith("72 fury-warrior ")]
    for item, row in zip(equipment, rows, strict=True):
        slot = item["slot"]["type"]
        bonuses = item.get("bonus_list", [])
        if row[0] != slot or list(map(int, row[1:])) != [
            ids[slot],
            0,
            0,
            0,
            0,
            0,
            len(bonuses),
            *bonuses,
        ]:
            raise ValueError("unexpected control variant")

    def read(source, coated):
        result = {}
        with source.open() as f:
            for line in f:
                if not line.startswith("72 fury-warrior "):
                    continue
                row = line.split()
                slot = row[2]
                if slot in result or slot not in ids:
                    raise ValueError("unexpected control slot")
                result[slot] = parse(row, ids[slot], coated=coated)
        if result.keys() != ids.keys():
            raise ValueError("incomplete Fury control")
        return result

    base = read(path.with_name("base.txt"), False)
    if base != read(path, True):
        raise ValueError("Fury control oil mismatch")
    return base


def _market(path, answers):
    ids = {}
    slots = set()
    with path.open() as f:
        for line in f:
            if ".fury-warrior" not in line:
                continue
            _, _, key, ident, _, options = json.loads(line)
            if ids.setdefault(key, ident) != ident:
                raise ValueError("conflicting auction item")
            for slot, clears_hand, *_ in options:
                if clears_hand:
                    raise ValueError("Fury requires two weapons")
                slots.add((slot, key))
    items = {}
    with answers.open() as f:
        for line in f:
            if not line.startswith("72 "):
                continue
            row = line.split()
            key = row[2]
            if key not in ids:
                continue
            item = parse(row, ids[key], coated=False)
            if items.setdefault(key, item) != item:
                raise ValueError("conflicting market variants")
    if items.keys() != ids.keys():
        raise ValueError("incomplete Fury answers")
    return slots, items


def encode(gear):
    ratings = map(sum, zip(*(item.ratings for item in gear.values()), strict=True))
    values = list(ratings)
    for slot in HANDS:
        hand = gear[slot]
        if not hand.weapon:
            raise ValueError("missing Fury weapon")
        values.extend((hand.strength, *hand.weapon))
    values.append(sum(v.strength for k, v in gear.items() if k not in HANDS))
    values.append(sum(v.armor for v in gear.values()))
    # Pass final IDs, so the rotation recomputes 2p/4p once after all changes.
    values.extend(gear[slot].ident for slot in PLATE)
    return " ".join(map(str, values)) + "\n"


def build(owned: Path, answers: Path):
    """Read M60 coated.txt and adjacent owned.txt/base.txt/rust.jsonl, M56 answers.txt."""
    base = _owned(owned)
    slots, items = _market(owned.with_name("rust.jsonl"), answers)

    def line(changes):
        gear = base.copy()
        changed = set()
        for slot, key in changes:
            if slot in changed or slot not in base or (slot, key) not in slots:
                raise ValueError("unverified or duplicate slot")
            changed.add(slot)
            gear[slot] = items[key]
        return encode(gear)

    return line


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.parse_args().output.write_text(profile())
