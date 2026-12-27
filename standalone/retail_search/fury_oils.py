"""M77. Compare default and disabled oils on M52 Fury in fresh M70 snapshots.

SimC's minimum level warning does not stop enchant initialization
(engine/item/enchants.cpp:123-137). This checks simulator parity only.
Run from standalone with nice -n 15 python3 -m retail_search.fury_oils ROOT CSV.
"""

import argparse
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from .fury_build import Native
from .fury_confirm import settings
from .fury_passive_reference import DEFAULT, OILS
from .fury_raid import CONSUMABLES
from .fury_rank import SQUISH_ANSWERS
from .fury_report import write
from .fury_screen import offers
from .fury_slot_combat import HANDS, OIL, parse
from .market_effects import digest

# Minimum market level, both M69 corrected weapons and the closest observed
# levels on either side of the enchant floor. Test each lot in each hand.
LOTS = {
    (1925, 1288870015): (190946, 1),
    (127, 1860011066): (224636, 73),
    (1151, 1859556737): (224631, 78),
    (127, 1861699380): (244512, 100),
    (1403, 1292025373): (258950, 133),
}


def cases(root):
    answers = root / "m69/answers.txt"
    if digest(answers) != SQUISH_ANSWERS:
        raise ValueError("unverified allocations")
    selected = {}
    for cmd, (realm, key, lot, slot, item, *_) in offers(
        root / "m49/catalog", root / "m62/staged/rust.jsonl"
    ):
        pair = realm, lot[0]
        if pair not in LOTS:
            continue
        if item != LOTS[pair][0] or (pair, slot) in selected or slot not in HANDS:
            raise ValueError("unexpected oil control")
        selected[pair, slot] = cmd, key
    keys = {key for _, key in selected.values()}
    variants = {}
    with answers.open() as stream:
        for line in stream:
            if not line.startswith("72 "):
                continue
            row = line.split()
            key = row[2]
            if key in keys and variants.setdefault(key, row)[3:] != row[3:]:
                raise ValueError("ambiguous allocation")
    for pair, (item, level) in LOTS.items():
        for slot in HANDS:
            cmd, key = selected[pair, slot]
            row = variants[key]
            applied = parse(row, item, coated=False)
            if int(row[4]) != level or not applied.weapon:
                raise ValueError("unexpected weapon level")
            stats = list(map(int, row[11:57]))
            crit, haste, mastery, vers = stats[27:31]
            if applied.ratings != (crit + OIL, haste + OIL, mastery, vers):
                raise ValueError("unexpected oil in the Fury input")
            yield pair, slot.lower(), cmd, stats


def snapshot(binary, actor, args, swap, coated):
    cmd = [
        binary,
        actor,
        swap,
        *("iterations=3" if s.startswith("iterations=") else s for s in args),
        "seed=191009",
    ]
    if not coated:
        cmd.append("temporary_enchant=disabled")
    with TemporaryDirectory() as tmp:
        subprocess.run(cmd, check=True, capture_output=True, timeout=120, cwd=tmp)
        report = json.loads((Path(tmp) / "report.json").read_bytes())
    sim = report["sim"]
    (player,) = sim["players"]
    opts = sim["options"]
    if (
        report["git_revision"] != "18428cd"
        or opts["iterations"] != 3
        or opts["threads"] != 1
        or opts["seed"] != 191009
        or player["specialization"] != "Fury Warrior"
        or player["race"] != "dwarf"
        or player["level"] != 90
        or "talents=" + player["talents"] not in args
        or tuple(player[k] for k in CONSUMABLES) != DEFAULT
        or player["temporary_enchant"] != (OILS if coated else "disabled")
    ):
        raise ValueError("unexpected oil snapshot settings")
    warnings = [
        entry["message"]
        for entry in report.get("logs", [])
        if "(id=8052)" in entry["message"]
    ]
    return player, warnings


def compare(pair, slot, stats, bare, coated):
    item, level = LOTS[pair]
    before, off_warnings = bare
    after, warnings = coated
    if (
        off_warnings
        or len(warnings) != int(level < 120)
        or any(
            not s.endswith(
                f"requires a minimum ilevel of 120, item 'gildra_candidate' has {level}"
            )
            for s in warnings
        )
    ):
        raise ValueError("unexpected oil warning")
    for hand in ("main_hand", "off_hand"):
        a, b = before["gear"][hand], after["gear"][hand]
        raw = a["gildra_applied_stats_v1"]
        expected = list(raw)
        if (
            (a["id"], a["ilevel"]) != (b["id"], b["ilevel"])
            or a["unknown_bonus_count"]
            or b["unknown_bonus_count"]
            or len(raw) != 46
            or (hand == slot and (a["id"], a["ilevel"], raw) != (item, level, stats))
        ):
            raise ValueError("incorrect bare weapon")
        for i in (27, 28):
            expected[i] += OIL
        if b["gildra_applied_stats_v1"] != expected:
            raise ValueError("unexpected oil stat delta")
    row = dict(
        realm=pair[0],
        auction=pair[1],
        slot=slot,
        item=item,
        level=level,
        simc_8052_min_level_warning=int(bool(warnings)),
        weapon_stats_matched=46,
    )
    for index, name in enumerate(("crit", "haste"), 27):
        key = name + "_rating"
        low, high = (
            p["collected_data"]["buffed_stats"]["stats"][key] for p in (before, after)
        )
        if high - low != 2 * OIL:
            raise ValueError("incorrect character oil delta")
        row["weapon_bare_" + name] = stats[index]
        row["weapon_oiled_" + name] = int(
            after["gear"][slot]["gildra_applied_stats_v1"][index]
        )
        row["actor_bare_" + name] = int(low)
        row["actor_oiled_" + name] = int(high)
    return row


def run(root, output):
    binary = Native.ENCHANTS.executable(root)
    Native.ENCHANTS.verify(binary)
    actors, spec, args = settings(root)
    if args[0] != "armory.simc" or args.count("threads=1") != 1:
        raise ValueError("unexpected M52 plan")
    actor = actors / spec / args[0]
    rows = []
    for pair, slot, cmd, stats in cases(root):
        bare = snapshot(binary, actor, args[1:], cmd, False)
        coated = snapshot(binary, actor, args[1:], cmd, True)
        rows.append(compare(pair, slot, stats, bare, coated))
        print(pair, slot, "matched", flush=True)
    write(output, rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=lambda s: Path(s).resolve())
    parser.add_argument("output", type=Path)
    run(**vars(parser.parse_args()))
