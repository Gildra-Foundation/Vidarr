"""Measure one-at-a-time losses on the M52 Fury control without fitting scores."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import json
from pathlib import Path

from .legacy_effect import simulate
from .market_thresholds import BUILD, digest

RAID = (
    "arcane_intellect",
    "battle_shout",
    "blessing_of_the_bronze",
    "mark_of_the_wild",
    "power_word_fortitude",
    "skyfury",
    "chaos_brand",
    "mystic_touch",
    "hunters_mark",
    "mortal_wounds",
    "bleeding",
    "bloodlust",
)
CONSUMABLES = ("food", "flask", "potion", "augmentation")


def scenarios():
    yield "native", ()
    for name in RAID:
        yield name, (f"override.{name}=0",)
    for name in CONSUMABLES:
        yield name, (f"{name}=disabled",)
    yield "no_raid", ("optimal_raid=0",)
    yield "no_raid_or_consumables", (
        "optimal_raid=0",
        *(f"{name}=disabled" for name in CONSUMABLES),
    )


def measure(root, output, workers):
    binary = root / "m51/simc/engine/simc"
    if digest(binary) != BUILD:
        raise ValueError("unexpected binary")
    actors = root / "m52/actors"
    spec = "fury-warrior"
    args = json.loads((actors / spec / "plans.json").read_bytes())["args"]
    args = [
        {
            "deterministic=1": "deterministic=0",
            "report_details=0": "report_details=1",
        }.get(a, a)
        for a in args
    ]

    def fight(scenario):
        name, options = scenario
        case = dict(spec=spec, changes=[], args=[*args, *options])
        player = simulate(binary, actors, case, iterations=2000, seed=191009)
        data = player["collected_data"]
        dps = data["dps"]
        stats = data["buffed_stats"]["stats"]
        return (
            name,
            dps["mean"],
            dps["mean_std_dev"],
            stats["attack_power"],
            stats["mastery_rating"],
            stats["damage_versatility"],
        )

    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows = list(pool.map(fight, scenarios()))
    base = rows[0][1]
    with output.open("w") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(
            "disabled dps se attack_power mastery_rating versatility loss_pct".split()
        )
        for row in rows:
            writer.writerow([*row, round(100 * (1 - row[1] / base), 5)])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=lambda s: Path(s).resolve())
    p.add_argument("output", type=Path)
    p.add_argument("--workers", type=int, default=6)
    measure(**vars(p.parse_args()))
