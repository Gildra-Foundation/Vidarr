"""Cross-check seven level-90 healer mastery contributions against spell data and profile ratings."""
import argparse
import json
import re
import subprocess
from fractions import Fraction as Q
from pathlib import Path

from verify_healer_timing import rate, read
from verify_holy_priest import PROFILES, check
from verify_holy_spells import BUILD, ENGINE

# Spell IDs, first PvE effect, specialization. Do not equate the displayed
# stat with an unconditional healing multiplier (notably for Mistweavers).
SPELLS = {
    65: (183997, "1.5", "Holy Paladin"),
    105: (77495, "1.311", "Restoration Druid"),
    256: (271534, "1.35", "Discipline Priest"),
    257: (77485, "0.908437", "Holy Priest"),
    264: (77226, "3", "Restoration Shaman"),
    270: (117907, "31.185", "Mistweaver Monk"),
    1468: (363510, "1.8", "Preservation Evoker"),
}


def capture(binary, statistics, captures):
    rows = []
    for profile in read(PROFILES):
        spec = profile["spec"]
        sid, expected, name = SPELLS[spec]
        text = subprocess.check_output([binary, f"spell_query=spell.id={sid}"], text=True, timeout=30)
        check(all(value in text for value in (BUILD+" Live", "git build HEAD "+ENGINE, f"(id={sid})",
                                               "Mastery Affects Points (285)", "Mastery: ")), sid)
        check(re.search(rf"^Class +: {re.escape(name)}$", text, re.M), name)
        first = re.search(r"^#1 .*\n +Base Value: .* SP Coefficient: ([.0-9]+) ", text, re.M)
        check(first and Q(first[1]) == Q(expected), sid)
        coefficient = Q(expected)
        stats = read(statistics / f"{spec}.json")
        for key, value in profile["stats"].items():
            if isinstance(value, dict):
                check(all(stats[key][k] == v for k, v in value.items()), (spec, key))
            else:
                check(stats[key] == value, (spec, key))
        mastery = stats["mastery"]
        rating, bonus, value = (mastery[key] for key in ("rating_normalized", "rating_bonus", "value"))
        check(type(rating) is int and 0 < rating <= 9200 and value >= bonus > 0, spec)
        calculated = coefficient * rate(Q(rating, 46))
        check(abs(calculated-bonus) < Q(1, 1000), (spec, "profile rating bonus"))
        result = read(captures / f"control{spec}.json")
        check(result["role"] == "healer", spec)
        targets = [t for a in result["activities"] for t in a["targets"] if t.get("roleGain")]
        swaps = []
        for option, target in zip(profile["options"], targets, strict=True):
            check(target["verification"] == "variant_verified" and
                  (option["item"], option["old"], option["slot"]) ==
                  (target["itemId"], target["currentItemId"], target["slotType"]), "variant")
            gain = target["roleGain"]
            check(all(gain[k] == v for k, v in option["delta"].items()), "control delta")
            delta = target["stats"].get("mastery_rating", 0) - target["currentItem"]["stats"].get("mastery_rating", 0)
            check(delta == gain["mastery"] and type(delta) is int and 0 <= rating+delta <= 9200, "mastery delta")
            after = coefficient * rate(Q(rating + delta, 46))
            swaps.append(dict(item=option["item"], old=option["old"], slot=option["slot"],
                              ratingDelta=delta, contributionDelta=float(after-calculated)))
        rows.append(dict(spec=spec, spell=sid, coefficient=float(coefficient), rating=rating,
                         measured=float(bonus), calculated=float(calculated), total=float(value),
                         nonRatingComponent=float(value-bonus), swaps=swaps))
    check(sorted(r["spec"] for r in rows) == sorted(SPELLS), "specializations")
    return dict(build=BUILD, engine=ENGINE, calibration=False, profiles=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("binary", "statistics", "captures"):
        parser.add_argument(key, type=Path)
    print(json.dumps(capture(**vars(parser.parse_args())), indent=2))
