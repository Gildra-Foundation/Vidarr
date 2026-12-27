"""Fresh offline SimC baseline for the archived Slayer, with Armory differences."""

import argparse
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from .fury81_combat import args, SEED
from .fury90_import import archive, options, verify_actor
from .fury_build import Native

FIGHTS = 2000
RATINGS = ("crit_rating", "haste_rating", "mastery_rating", "versatility_rating")


def compare(slot, item, actual):
    ids = [s["spell"]["id"] for s in item.get("spells", [])]
    if (
        actual["id"] != item["item"]["id"]
        or actual["ilevel"] != item["level"]["value"]
        or actual["set_id"] != item.get("set", {}).get("item_set", {}).get("id", 0)
        or actual["encoded_item"] != actual["name"] + options(slot, item)
        or actual["socket_colors"].count(7) != len(item.get("sockets", []))
        or actual.get("gildra_item_spells_v1", [])[::5] != ids
        or actual.get("gildra_item_handlers_v1", [])[::4]
        != (ids + ([1241723] if slot == "off_hand" else []))
        or actual["unknown_bonus_count"]
        or not 0 <= actual["required_level"] <= 90
        or actual["required_profession_id"]
        or not actual["content_tuning_known"]
        or not actual["redirected_stats_known"]
    ):
        raise ValueError(f"unverified {slot}")
    if "weapon" in item:
        weapon, roll = item["weapon"], actual["gildra_weapon"]
        if (roll["minDamage"], roll["maxDamage"], roll["speedSeconds"] * 1000) != (
            weapon["damage"]["min_value"],
            weapon["damage"]["max_value"],
            weapon["attack_speed"]["value"],
        ):
            raise ValueError("unmatched weapon")
    stats = {
        v["type"]["type"].lower(): v["value"]
        for v in item["stats"]
        if not v.get("is_negated")
    }
    strength = sum(
        actual.get(k, 0) for k in ("strength", "stragi", "strint", "stragiint")
    )
    if (strength, actual.get("stamina", 0)) != (
        stats.get("strength", 0),
        stats.get("stamina", 0),
    ):
        raise ValueError("unmatched strength or stamina")
    # Compare pre-oil ratings. The M70 applied-stats vector already includes oils.
    armory = [stats.get(k, 0) for k in (*RATINGS[:3], "versatility")]
    native = [actual.get(k, 0) for k in RATINGS]
    if native != armory:
        return dict(armory=armory, simc=native)


def validate(report, profile, items, consumes):
    sim = report["sim"]
    expected = dict(
        iterations=FIGHTS + 1,
        seed=SEED,
        max_time=120,
        desired_targets=1,
        vary_combat_length=0,
        fixed_time=True,
        threads=1,
        optimal_raid=1,
        fight_style="Patchwerk",
    )
    if (
        report["git_revision"] != "18428cd"
        or not report["no_networking"]
        or sim["options"]["dbc"]["version_used"] != "Live"
        or sim["options"]["dbc"]["Live"]["build_level"] != 69587
        or any(sim["options"][k] != v for k, v in expected.items())
    ):
        raise ValueError("unexpected SimC settings")
    (p,) = sim["players"]
    verify_actor(p, profile.split("talents=")[1].splitlines()[0])
    if (
        p["role"] != "attack"
        or set(p["gear"]) != set(items)
        or any(p[k] != v for k, v in consumes.items())
    ):
        raise ValueError("unintended profile change")
    gaps = {}
    for slot, item in items.items():
        delta = compare(slot, item, p["gear"][slot])
        if delta:
            gaps[slot] = delta
    actions = {
        a["name"]: a["num_executes"]["mean"]
        for a in p["stats"]
        if a.get("num_executes", {}).get("mean", 0) > 0
    }
    buffs = {v["name"] for v in p["buffs"] if v.get("start_count", 0) > 0}
    if (
        not {"ancestral_call", "slayers_strike", "perfected_guillotine", "venomfang"}
        <= actions.keys()
        or not {"berserk", "focus_of_ulatek", "fury_mid2_4pc_crit"} <= buffs
    ):
        raise ValueError("missing racial, Slayer or gear effect")
    dps = p["collected_data"]["dps"]
    if dps["count"] != FIGHTS or not 0 < dps["mean"] < float("inf"):
        raise ValueError("invalid result")
    return dict(
        fights=FIGHTS,
        seed=SEED,
        dps=dps["mean"],
        se=dps["mean_std_dev"],
        ratings=RATINGS,
        differences=gaps,
        ancestral_call=actions["ancestral_call"],
        whirlwind=actions.get("whirlwind", 0),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=lambda s: Path(s).resolve())
    binary = Native.ENCHANTS.executable(parser.parse_args().root)
    Native.ENCHANTS.verify(binary)
    profile, items, consumes = archive()
    with TemporaryDirectory() as work:
        (Path(work) / "archived.simc").write_text(profile)
        subprocess.run(
            [binary, "archived.simc", *args(FIGHTS, SEED)],
            cwd=work,
            timeout=300,
            check=True,
            capture_output=True,
        )
        report = json.loads((Path(work) / "report.json").read_bytes())
    print(json.dumps(validate(report, profile, items, consumes), indent=2))


if __name__ == "__main__":
    main()
