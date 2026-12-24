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
    if not cls and p["talents"] != m.BUILDS[build]:
        raise ValueError("Unexpected talent string")
    sums = dict.fromkeys(
        SOURCES
        + (("lunar_storm",) if build in m.WITH_STORM else ())
        + (("sanctified_armaments",) if build in m.WITH_ARMAMENTS else ())
        + (("moonlight_chakram_damage",) if build in m.CHAKRAM else ()),
        0.0,
    )
    for s in p["stats"]:
        if s["name"] == "moonlight_chakram":
            (child,) = s["children"]
            sums[child["name"]] += child["portion_aps"]["mean"]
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
        yield "both_procs", m.MID2_CLASS, r, 278000100 + i


def hero_cases():
    for i, build in enumerate(m.HERO):
        for j, r in enumerate(m.RATINGS if build == "hero_seven" else m.RATINGS[:1]):
            yield build, "", r, 283000000 + 100 * i + j


def cases():
    for i, build in enumerate(("tenacious", "bullseye", "master", "both_procs")):
        for j, r in enumerate(
            ((700, 800, 550, 350), (137, 1050, 0, 0), (900, 420, 810, 270))
        ):
            yield build, "", r, 275000000 + i * 100 + j


if __name__ == "__main__":
    if "--chakram" in sys.argv:
        rows = [
            (b, "", r, 304000000 + 100 * i + j)
            for i, b in enumerate(m.CHAKRAM)
            for j, r in enumerate(m.RATINGS)
        ]
    elif "--armaments" in sys.argv:
        rows = [
            ("sanctified_armaments", "", r, 300000000 + i)
            for i, r in enumerate(m.RATINGS)
        ]
    elif "--storm" in sys.argv:
        rows = [("lunar_storm", "", r, 296000000 + i) for i, r in enumerate(m.RATINGS)]
    elif "--moon" in sys.argv:
        rows = [
            ("moons_blessing", "", r, 292000000 + i) for i, r in enumerate(m.RATINGS)
        ]
    elif "--stars" in sys.argv:
        rows = [("stargazer", "", r, 288000000 + i) for i, r in enumerate(m.RATINGS)]
    elif "--hero-seven" in sys.argv:
        rows = hero_cases()
    elif "--class" in sys.argv:
        rows = class_cases()
    else:
        rows = cases()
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
            *(
                ["lunar_storm", "sanctified_armaments", "moonlight_chakram_damage"]
                if "--chakram" in sys.argv
                else (
                    ["lunar_storm", "sanctified_armaments"]
                    if "--armaments" in sys.argv
                    else ["lunar_storm"] if "--storm" in sys.argv else []
                )
            ),
            "dps",
            "se",
        )
    )
    with ThreadPoolExecutor(4) as pool:
        for row in pool.map(sample, [(sys.argv[1], *case) for case in rows]):
            writer.writerow(row)
            sys.stdout.flush()
