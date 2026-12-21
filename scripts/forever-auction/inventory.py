"""Generate the Forever auction calibration inventory from pinned source blobs."""
import argparse
import json
import re
import subprocess
from pathlib import Path

FOREVERSIMS = "ea291ead6723893c4e491197b2b6eb0fcb7b35a7"
WOWSIMS = "3e8c0ec07c76c20a0ca36284ecfc42a236276aa2"
OUTPUT = Path(__file__).with_name("coverage.json")


def blob(checkout, revision, path):
    return subprocess.check_output(
        ["git", "-C", checkout, "show", f"{revision}:{path}"], text=True
    )


def proto_enum(source, name):
    block = re.search(r"^enum " + name + r"\s*\{([^}]+)\}", source, re.M)
    if not block:
        raise ValueError(f"Missing WoWSims enum {name}")
    entries = re.findall(r"^\s*(" + name + r"\w+)\s*=\s*(\d+)\s*;", block[1], re.M)
    result = {key: int(index) for key, index in entries}
    if not result or len(set(result.values())) != len(entries):
        raise ValueError(f"Missing or ambiguous {name} indices")
    return result


RATING_CONSTANTS = {
    "StatHitRating": "HitRatingPerHitPercent", "StatCritRating": "CritRatingPerCritPercent",
    "StatHasteRating": "HasteRatingPerHastePercent", "StatExpertiseRating": "ExpertiseRatingPerExpertisePercent",
    "StatDefenseRating": "DefenseRatingPerDefenseLevel", "StatBlockRating": "BlockRatingPerBlockPercent",
    "StatDodgeRating": "DodgeRatingPerDodgePercent", "StatParryRating": "ParryRatingPerParryPercent",
}


def rating_divisors(source):
    constants = dict(re.findall(r"^const (\w+) = ([0-9.]+)$", source, re.M))
    return {stat: float(constants[name]) for stat, name in RATING_CONSTANTS.items()}


def generate(foreversims, wowsims):
    def data(path):
        return json.loads(blob(foreversims, FOREVERSIMS, path))

    engine = data("engine-rs/data/engine_data.json")
    paladin = data("engine-rs/data/paladin_data.json")
    bootstrap = data("web/data/spec-bootstrap.json")
    profiles = bootstrap["forever_bis"]["profiles"]
    rules = engine["EQUIPMENT_RULES"]
    classes = {}
    for name in sorted(engine["CLASS_BASE"]):
        classes[name] = dict(
            races=engine["CLASS_RACES"][name],
            armor=rules["armor_order"][:rules["armor_max"][name] + 1],
            weapons=rules["class_weapons"][name],
            dualWield=name in rules["dual_wield_classes"],
            specs={},
        )

    for spec, row in engine["SPEC_MAP"].items():
        classes[row["class_name"]]["specs"][spec] = dict(role=row["role"], engine="spec")
    for name, role in (("retribution", "dps"), ("protection", "tank")):
        if not paladin.get(f"{name}_build") or not paladin["phase6_gear"].get(name):
            raise ValueError(f"Missing dedicated Paladin preset {name}")
        classes["Paladin"]["specs"][f"paladin-{name}"] = dict(role=role, engine="paladin")

    specs = {spec: row for cls in classes.values() for spec, row in cls["specs"].items()}
    if set(specs) != {key.split("/")[0] for key in profiles}:
        raise ValueError("Mismatch between engine specializations and gear presets")
    for spec, row in specs.items():
        row["variants"] = sorted(key.split("/", 1)[1] for key in profiles if key.startswith(spec + "/"))

    stats = set()
    for path in ("items.json", "engine-items-extra.json"):
        for item in data("web/data/" + path)["items"]:
            stats.update(item.get("stats") or {})
    for path in ("CLASS_BASE", "BUFF_STATS", "CONSUME_STATS"):
        for values in engine[path].values():
            stats.update(values)
    for choices in data("web/data/enchants.json")["slots"].values():
        for enchant in choices:
            stats.update(enchant.get("stats", {}))
    stats.update(paladin["direct_stats"])
    stats.update(paladin["classic_primary"])
    proto = blob(wowsims, WOWSIMS, "proto/common.proto")
    return dict(
        revisions=dict(foreverSims=FOREVERSIMS, wowSims=WOWSIMS),
        classes=classes, slots=rules["slots"], engineInputStatKeys=sorted(stats),
        marketStatIndices=proto_enum(proto, "Stat"),
        ratingPerUnit=rating_divisors(blob(wowsims, WOWSIMS, "sim/core/base_stats_auto_gen.go")),
        marketPseudoStatIndices=proto_enum(proto, "PseudoStat"),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("foreversims", type=Path)
    parser.add_argument("wowsims", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    inventory = json.dumps(generate(args.foreversims, args.wowsims), indent=2) + "\n"
    if args.check:
        if inventory != OUTPUT.read_text():
            raise SystemExit("Committed Forever auction inventory differs from pinned inputs")
    else:
        OUTPUT.write_text(inventory)
