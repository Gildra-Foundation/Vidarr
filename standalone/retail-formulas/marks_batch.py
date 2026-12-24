"""Fresh SimC DPS samples for Marksmanship with auto shots and uneven ratings."""

import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile

RATINGS = [
    (700, 800, 550, 350),
    (950, 550, 550, 350),
    (450, 1050, 550, 350),
    (700, 550, 800, 350),
    (700, 800, 300, 600),
    (300, 1500, 300, 300),
]
N = 5000


def sample(sim, level, ratings, seed, n=N):
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "fight.json"
        subprocess.run(
            [
                sim,
                "tests/marks.simc",
                "actions=auto_shot",
                "actions+=/arcane_shot",
                "actions+=/steady_shot",
                f"main_hand=rangercaptains_lethal_recurve,id=249288,ilevel={level}",
                *[
                    f"gear_{s}_rating={v}"
                    for s, v in zip(
                        ("crit", "haste", "mastery", "versatility"),
                        ratings,
                        strict=True,
                    )
                ],
                "max_time=120",
                f"iterations={n+1}",
                f"seed={seed}",
                f"json2={report}",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        doc = json.loads(report.read_text())
    p = doc["sim"]["players"][0]
    gear = p["gear"]["main_hand"]
    bow = gear["gildra_weapon"]
    d = p["collected_data"]["dps"]
    if (
        doc["git_revision"] != "18428cd"
        or d["count"] != n
        or doc["sim"]["options"]["seed"] != seed
        or bow["speedSeconds"] != 3
        or not gear["gildra_no_item_effects"]
    ):
        raise ValueError(level)
    shots = {
        s["name"]: s["num_direct_results"]["mean"]
        for s in p["stats"]
        if "num_direct_results" in s
    }
    if set(shots) != {"auto_shot", "arcane_shot", "steady_shot"}:
        raise ValueError(shots)
    return (
        level,
        gear["agility"],
        int(bow["minDamage"] + bow["maxDamage"]),
        *ratings,
        seed,
        n,
        shots["auto_shot"],
        shots["arcane_shot"],
        shots["steady_shot"],
        d["mean"],
        d["mean_std_dev"],
    )


if __name__ == "__main__":
    w = csv.writer(sys.stdout, lineterminator="\n")
    w.writerow(
        "ilevel agility weapon_sum crit haste mastery versatility seed n auto arcane steady dps se".split()
    )
    for i, level in enumerate((269, 287)):
        for j, r in enumerate(RATINGS):
            w.writerow(sample(sys.argv[1], level, r, 71000000 + i * 100 + j))
