"""Interventions on two M60 actors. No market DPS values are calibration inputs."""

import argparse
import csv
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from .legacy_effect import simulate
from .market_effects import digest
from .market_thresholds import BUILD

SEED = 91243
ITERATIONS = 750
BUFFS = (
    "potion_of_recklessness_Mastery",
    "potion_of_recklessness_Crit",
    "nullsight",
    "alnsight",
    "alnscorned_essence",
)


def trials():
    aug = "augmentation-evoker"
    pair = [
        "head=gildra_candidate,id=38440,source=local,content_tuning=1734",
        "legs=gildra_candidate,id=38416,source=local,content_tuning=1734",
    ]
    for name, changes in [
        ("base", []),
        ("tie", ["enchant_crit_rating=21"]),
        ("cross", ["enchant_crit_rating=22"]),
        ("pair", pair),
    ]:
        yield aug, name, changes
        yield aug, name + "_disabled", changes + ["potion=disabled"]
    first = "trinket1=control_one,stats=9int"
    second = "trinket2=control_two,stats=117mastery_53avoidance"
    for name, changes in [
        ("base", []),
        ("without_vaelgor", [first]),
        ("without_gaze", [second]),
        ("without_both", [first, second]),
    ]:
        yield "balance-druid", name, changes


def run(binary, actors, output):
    if digest(binary) != BUILD:
        raise ValueError("unexpected binary")

    def sample(trial):
        spec, name, changes = trial
        plan = json.loads((actors / spec / "plans.json").read_text())
        args = [
            {
                "report_details=0": "report_details=1",
                "deterministic=1": "deterministic=0",
            }.get(x, x)
            for x in plan["args"]
        ]
        actor = simulate(
            binary,
            actors,
            dict(spec=spec, args=args, changes=changes),
            iterations=ITERATIONS,
            seed=SEED,
        )
        collected = actor["collected_data"]
        buffed = collected["buffed_stats"]
        uptime = {x["name"]: x.get("uptime", 0) for x in actor["buffs"]}
        stats = [
            buffed["stats"].get(k + "_rating", 0)
            for k in ("crit", "haste", "mastery", "versatility")
        ]
        return [
            spec,
            name,
            SEED,
            ITERATIONS,
            collected["dps"]["mean"],
            buffed["attribute"]["intellect"],
            *stats,
            *(uptime.get(k, 0) for k in BUFFS),
        ]

    with ThreadPoolExecutor(max_workers=2) as pool:
        rows = list(pool.map(sample, trials()))
    if any(row[5:10] != rows[8][5:10] for row in rows[9:]):
        raise ValueError("trinket controls changed static stats")
    with output.open("w") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(
            [
                "spec",
                "trial",
                "seed",
                "iterations",
                "dps",
                "int",
                "crit",
                "haste",
                "mastery",
                "vers",
                *BUFFS,
            ]
        )
        writer.writerows(rows)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for field in ("binary", "actors", "output"):
        p.add_argument(field, type=lambda s: Path(s).resolve())
    run(**vars(p.parse_args()))
