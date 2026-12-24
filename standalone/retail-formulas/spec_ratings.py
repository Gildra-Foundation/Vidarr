"""Cross-check differences in precombat bonuses with fixed class passives."""

import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from source import LEVEL, REVISION

FIELDS = (
    "crit_rating",
    "haste_rating",
    "versatility_rating",
    "leech_rating",
    "attack_crit",
    "spell_crit",
    "attack_haste",
    "spell_haste",
    "damage_versatility",
    "heal_versatility",
    "mitigation_versatility",
    "leech_pct",
)


def stats(sim, name, rating):
    actor, role = (
        name.lower()
        .replace("death_knight", "deathknight")
        .replace("demon_hunter", "demonhunter")
        .split("_", 1)
    )
    args = [
        f"{actor}=Probe",
        f"spec={role}",
        f"level={LEVEL}",
        "actions.precombat=snapshot_stats",
        "actions=wait,sec=1",
        "max_time=1",
        "threads=1",
        "iterations=3",
        "vary_combat_length=0",
        "fixed_time=1",
        "optimal_raid=0",
        "seed=192830",
        "food=disabled",
        "flask=disabled",
        "potion=disabled",
        "augmentation=disabled",
    ]
    if actor == "priest" and role in ("holy", "discipline"):
        args.append("allow_experimental_specializations=1")
    if role in ("holy", "discipline", "restoration", "preservation", "mistweaver"):
        args.append("role=spell")
    profile = (
        Path(sys.argv[2]) / "profiles" / "MID1" / ("MID1_" + name.title() + ".simc")
    )
    if profile.exists():
        args.extend(
            s
            for s in profile.read_text().splitlines()
            if s.startswith(("main_hand=", "off_hand="))
        )
    elif actor == "deathknight":
        args.append("main_hand=bellamys_final_judgement,id=249277,bonus_id=12806/13335")
    args.extend(f"gear_{key}={rating}" for key in FIELDS[:4])
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "stats.json"
        result = subprocess.run(
            [sim, *args, f"json2={path}"],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=60,
        )
        if result.returncode:
            if (
                (
                    "not currently supported" in result.stdout
                    or "not supported" in result.stdout
                )
                and "No active players" in result.stdout
                and REVISION in result.stdout
            ):
                return None
            raise ValueError((name, result.stdout[-340:]))
        doc = json.loads(path.read_text())
    p = doc["sim"]["players"][0]
    if (
        doc["git_revision"] != REVISION
        or p["specialization"].replace(" ", "").lower() != role.replace("_", "") + actor
    ):
        raise ValueError((name, p["specialization"]))
    s = p["collected_data"]["buffed_stats"]["stats"]
    return [s[k] for k in FIELDS]


if __name__ == "__main__":
    specs = json.loads(Path("data/manifest.json").read_text())["specs"]
    w = csv.writer(sys.stdout, lineterminator="\n")
    w.writerow(["spec", "name", "input", *FIELDS])
    for key, (_, name) in specs.items():
        for rating in [311, 1937]:
            row = stats(sys.argv[1], name, rating)
            if row is None:
                w.writerow([key, name, "unsupported"])
                break
            w.writerow([key, name, rating, *row])
