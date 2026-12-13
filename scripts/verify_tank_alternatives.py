"""Measure every eligible slot alternative with the independent local SimC build."""

import argparse
import hashlib
import json
import math
import statistics
import subprocess
import tempfile
from pathlib import Path

ENCOUNTERS = {
    "magic": "spell_nuke,damage=375000,cooldown=4",
    "melee": "auto_attack,damage=275000,attack_speed=2",
}
SLOTS = {"FEET": "feet", "WRIST": "wrists", "SHOULDER": "shoulders"}
REV = "8845492f54f3bf191ad79c09491c0c69d034ab28"


def require(ok, why):
    if not ok:
        raise ValueError(why)


def measure(engine, armory, kind, target, *, seed=None):
    expected = {
        SLOTS.get(
            r["slot"]["type"],
            r["slot"]["type"].lower().replace("_1", "1").replace("_2", "2"),
        ): (r["item"]["id"], r["level"]["value"])
        for r in armory["equipment"]["equipped_items"]
        if r["slot"]["type"] not in ("SHIRT", "TABARD")
    }
    actions = (ENCOUNTERS["melee"] + "/" + ENCOUNTERS["magic"]
               if kind == "mixed" else ENCOUNTERS[kind])
    args = [
        engine.resolve(),
        "local_json=profile,spec=specializations,equipment=equipment",
        "iterations=750",
        "max_time=120",
        "desired_targets=1",
        "vary_combat_length=0",
        "fixed_time=1",
        "threads=1",
        "deterministic=1",
        "calculate_scale_factors=0",
        "report_details=1",
        "fight_style=Patchwerk",
        "json=out,version=2,full_states=0",
        "talents=" + armory["activeTalentLoadout"],
        "role=tank",
    ]
    if seed is not None:
        require(type(seed) is int and seed > 0, "Invalid sampling seed")
        args.append(f"seed={seed}")
    if target:
        slot = SLOTS[target["slotType"]]
        ident = target["itemId"]
        expected[slot] = (ident, target["itemLevel"])
        require(
            target["modifiers"] == [{"type": 9, "value": 90}]
            and not target.get("imported"),
            "Unexpected modifiers",
        )
        bonuses = "/".join(map(str, target["bonusIds"]))
        args.append(
            f"{slot}=gildra_candidate,id={ident},source=local,context={target['contextId']},drop_level=90,bonus_id={bonuses}"
        )
    args.extend(["enemy=GearTest", "actions=" + actions])
    with tempfile.TemporaryDirectory() as td:
        folder = Path(td)
        for key in ("profile", "specializations", "equipment"):
            (folder / key).write_text(json.dumps(armory[key]))
        run = subprocess.run(
            args, check=False, cwd=td, capture_output=True, timeout=120
        )
        require(run.returncode == 0, "SimC rejected the snapshot")
        doc = json.loads((folder / "out").read_bytes())
    require(doc["git_revision"] == REV[:7], "Wrong SimC revision")
    player = doc["sim"]["players"][0]
    gear = {k: v for k, v in player["gear"].items() if k not in ("shirt", "tabard")}
    require(
        {k: (v.get("id"), v.get("ilevel")) for k, v in gear.items()} == expected,
        "Different equipped items",
    )
    require(
        all(
            v["unknown_bonus_count"] == 0
            and v["content_tuning_known"]
            and v["redirected_stats_known"]
            for v in gear.values()
        ),
        "Incomplete item data",
    )
    data = player["collected_data"]
    rates = data["gildra_tank_rates_v1"]
    require(
        len(rates) == 749
        and data["fight_length"]["mean"] == 120
        and all(math.isfinite(x) and x >= 0 for x in rates),
        "Incomplete fights",
    )
    result = {
        "profile": kind,
        "samples": len(rates),
        "dtps": statistics.mean(rates),
        "dtpsStandardError": statistics.stdev(rates) / math.sqrt(len(rates)),
        "deaths": data.get("deaths", {}).get("count", 0),
        "healing": data.get("hps", {}).get("mean", 0),
        "absorption": data.get("aps", {}).get("mean", 0),
    }
    if kind == "mixed":
        result["sources"] = mixed_sources(doc["sim"]["targets"])
    return result


def mixed_sources(targets):
    require(len(targets) == 1 and targets[0]["name"] == "GearTest", "Different attacker")
    sources = {}
    for attack in ("melee_main_hand", "spell_nuke"):
        # SimC appends the target name. Do not retain it in the report.
        actions = [r for r in targets[0]["stats"] if r["name"].startswith(attack + "_")]
        require(len(actions) == 1, "Missing or duplicate incoming action")
        casts = actions[0]["num_executes"]["mean"]
        amount = actions[0]["actual_amount"]["mean"]
        require(all(type(n) in (float, int) and math.isfinite(n) and n > 0 for n in (casts, amount)),
                "Inactive attacker")
        sources[attack] = {"executions": casts, "amount": amount}
    return sources


def run(engine, inputs, out, mixed=False):
    with engine.open("rb") as binary:
        sha256 = hashlib.file_digest(binary, "sha256").hexdigest()
    require(
        sha256 == "969645547806ef7b24d28b339eeaa2d17e3aa2c03972f3da5d28d53676b9304f",
        "Different instrumented engine",
    )
    rows = []
    for spec in (268, 581):
        snapshot = json.loads((inputs / f"base{spec}-input.json").read_bytes())
        armory = snapshot["armory"]
        require(
            armory["activeSpecializationId"] == spec and snapshot["full"],
            "Wrong profile",
        )
        choices = [
            o["target"] for o in snapshot["options"] if o["target"].get("roleGain")
        ]
        require(
            sorted(t["itemId"] for t in choices)
            == [159327, 251135, 251153, 251183, 268240, 268261],
            "Unexpected option set",
        )
        for t in [None, *sorted(choices, key=lambda t: t["itemId"])]:
            row = {
                "spec": spec,
                "itemId": t["itemId"] if t else 0,
                "slot": t["slotType"] if t else None,
                "trials": [measure(engine, armory, k, t) for k in (["mixed"] if mixed else ENCOUNTERS)],
            }
            rows.append(row)
            print(spec, row["itemId"], [r["dtps"] for r in row["trials"]], flush=True)
    out.write_text(
        json.dumps({"engine": REV, "binary": sha256, "rows": rows}, indent=2) + "\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("engine", "inputs", "out"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--mixed", action="store_true")
    run(**vars(parser.parse_args()))
