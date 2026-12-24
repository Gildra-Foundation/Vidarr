"""Fresh SimC source totals for fixed-time Sentinel controls."""

import csv
import json
import subprocess
import tempfile
import sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import marks_batch as m

SOURCES = (
    "auto_shot",
    "arcane_shot",
    "steady_shot",
    "aimed_shot",
    "rapid_fire",
    "explosive_shot",
    "kill_shot",
    "volley",
    "master_marksman",
)
RATINGS = ("crit", "haste", "mastery", "versatility")
N = 16000


def sample(args):
    sim, build, cls, ratings, seed = args
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "fight.json"
        subprocess.run(
            [
                sim,
                *m.profile(build),
                *(["class_talents=" + cls] if cls else []),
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
        )
        doc = json.loads(report.read_text())
    p = doc["sim"]["players"][0]
    d = p["collected_data"]["dps"]
    gear = p["gear"]["main_hand"]
    bow = gear["gildra_weapon"]
    if (
        doc["git_revision"] != "18428cd"
        or d["count"] != N
        or doc["sim"]["options"]["seed"] != seed
        or bow["speedSeconds"] != 3
        or not gear["gildra_no_item_effects"]
    ):
        raise ValueError(seed)
    sums = dict.fromkeys(SOURCES, 0.0)
    for s in p["stats"]:
        if "portion_aps" in s:
            sums[s["name"].removesuffix("_unload")] += s["portion_aps"]["mean"]
    if abs(sum(sums.values()) - d["mean"]) > 1e-6:
        raise ValueError(sums)
    return (
        build,
        cls,
        p["talents"],
        gear["agility"],
        int(bow["minDamage"] + bow["maxDamage"]),
        *ratings,
        seed,
        N,
        *sums.values(),
        d["mean"],
        d["mean_std_dev"],
    )


MID2_CLASS = (
    "precision_strikes:1/"
    "rejuvenating_wind:1/"
    "serrated_tips:2/"
    "unnatural_causes:1/"
    "specialized_arsenal:1/"
    "lone_survivor:1/"
    "tar_trap:1/"
    "disruptive_rounds:1/"
    "trigger_finger:2/"
    "natural_mending:2/"
    "counter_shot:1/"
    "pathfinding:1/"
    "padded_armor:1/"
    "keen_eyesight:2/"
    "posthaste:1/"
    "born_to_be_wild:2/"
    "misdirection:1/"
    "hunters_avoidance:1/"
    "improved_aspect_of_the_turtle:1/"
    "intimidation:1/"
    "scouts_instincts:1/"
    "improved_aspect_of_the_cheetah:1/"
    "catlike_reflexes:1/"
    "touch_of_grass:2/"
    "binding_shot:1/"
    "horsehair_tether:1/"
    "combat_experience:1/"
    "guardians_hide:1"
)


def class_cases():
    for i, talent in enumerate(
        (
            "precision_strikes:1",
            "keen_eyesight:1",
            "keen_eyesight:2",
            "serrated_tips:1",
            "serrated_tips:2",
            "specialized_arsenal:1",
            "trigger_finger:1",
            "trigger_finger:2",
            "unnatural_causes:1",
            "combat_experience:1",
        )
    ):
        yield "both_procs", talent, (700, 800, 550, 350), 278000000 + i
    for i, r in enumerate(
        (
            (700, 800, 550, 350),
            (137, 1050, 0, 0),
            (900, 420, 810, 270),
            (1720, 540, 100, 40),
            (250, 1650, 100, 400),
            (0, 0, 0, 0),
        )
    ):
        yield "both_procs", MID2_CLASS, r, 278000100 + i


def cases():
    for i, build in enumerate(("tenacious", "bullseye", "master", "both_procs")):
        for j, r in enumerate(
            ((700, 800, 550, 350), (137, 1050, 0, 0), (900, 420, 810, 270))
        ):
            yield build, "", r, 275000000 + i * 100 + j


if __name__ == "__main__":
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        (
            "build",
            "class",
            "code",
            "agility",
            "weapon_sum",
            *RATINGS,
            "seed",
            "n",
            *SOURCES,
            "dps",
            "se",
        )
    )
    with ThreadPoolExecutor(4) as pool:
        for row in pool.map(
            sample,
            [
                (sys.argv[1], *case)
                for case in (class_cases() if "--class" in sys.argv else cases())
            ],
        ):
            writer.writerow(row)
            sys.stdout.flush()
