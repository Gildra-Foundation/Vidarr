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
        for row in pool.map(sample, [(sys.argv[1], *case) for case in cases()]):
            writer.writerow(row)
            sys.stdout.flush()
