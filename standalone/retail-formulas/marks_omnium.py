"""Audit the archived MID2 rune selection separately from race, gear and sets."""

import argparse
import csv
import json
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import marks_batch as m
from marks_sources import RATINGS, SOURCES, N

RUNES = m.RUNES
NAMES = (
    *SOURCES,
    "lunar_storm",
    "sanctified_armaments",
    "moonlight_chakram_damage",
    "rune_of_unleashed_fire",
    "rune_of_unleashed_fire_lingering",
)


def sample(args):
    sim, i, ratings, healing, race = args
    runes = RUNES if healing else RUNES.replace("136819:1/", "")
    seed = (311000000 if race == "dwarf" else 307000000) + i
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "fight.json"
        subprocess.run(
            [
                sim,
                *m.profile("radiant_edge"),
                "race=" + race,
                "omnium_talents=" + runes,
                "main_hand=rangercaptains_lethal_recurve,id=249288,ilevel=287",
                *[
                    f"gear_{s}_rating={v}"
                    for s, v in zip(RATINGS, ratings, strict=True)
                ],
                "max_time=120",
                f"iterations={N+1}",
                f"seed={seed}",
                f"json2={report}",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        doc = json.loads(report.read_text())
    p = doc["sim"]["players"][0]
    d = p["collected_data"]["dps"]
    gear = p["gear"]["main_hand"]
    bow = gear["gildra_weapon"]
    if (
        doc["git_revision"] != "18428cd"
        or p["race"] != race
        or p["talents"] != m.BUILDS["radiant_edge"]
        or d["count"] != N
        or doc["sim"]["options"]["seed"] != seed
        or bow["speedSeconds"] != 3
        or not gear["gildra_no_item_effects"]
    ):
        raise ValueError("Unexpected control")
    sums = dict.fromkeys(NAMES, 0.0)
    for s in p["stats"]:
        for part in (s, *s.get("children", [])):
            if "portion_aps" in part:
                sums[part["name"].removesuffix("_unload")] += part["portion_aps"][
                    "mean"
                ]
    if abs(sum(sums.values()) - d["mean"]) > 1e-6 or not all(sums.values()):
        raise ValueError(sums)
    (buff,) = [b for b in p["buffs"] if b["name"] == "rune_of_masterful_cunning"]
    (fire,) = [s for s in p["stats"] if s["id"] == 1286970]
    return (
        p["talents"],
        gear["agility"],
        int(bow["minDamage"] + bow["maxDamage"]),
        *ratings,
        seed,
        N,
        *sums.values(),
        d["mean"],
        d["mean_std_dev"],
        buff["uptime"],
        buff["start_count"] + buff["refresh_count"],
        fire["num_direct_results"]["mean"],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("sim")
    parser.add_argument("--race", choices=["human", "dwarf"], default="human")
    options = parser.parse_args()
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        (
            "code",
            "agility",
            "weapon_sum",
            *RATINGS,
            "seed",
            "n",
            *NAMES,
            "dps",
            "se",
            "uptime_pct",
            "grants",
            "fire_hits",
        )
    )
    with ThreadPoolExecutor(4) as pool:
        results = pool.map(
            sample,
            [
                (options.sim, i, r, h, options.race)
                for i, r in enumerate(m.RATINGS)
                for h in (True, False)
            ],
        )
        for full, without in zip(results, results, strict=True):
            if full != without:
                raise ValueError(
                    ("Self-Mending changed outgoing damage", full, without)
                )
            writer.writerow(full)
            sys.stdout.flush()
