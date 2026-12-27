"""M74. Separate the mastery and repeat-swing components of Skyfury in native Fury."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from math import isclose
from pathlib import Path

from .fury_build import Native
from .fury_confirm import settings
from .fury_lust_reference import N, SEED, uptime
from .fury_passive_reference import DEFAULT, OILS, scenarios
from .fury_raid import CONSUMABLES
from .legacy_effect import simulate

# The control keeps every other raid effect. Spell 462854 effect 1 adds flat
# mastery points, while the independent proc chance controls repeat swings.
TOGGLES = {
    "off": ["override.skyfury=0"],
    "mastery": ["override.spell_data=spell.462854.proc_chance=0"],
    "proc": ["override.spell_data=effect.1173055.base_value=0"],
    "both": [],
}


def extract(mode, sky, actor):
    if (
        actor["specialization"] != "Fury Warrior"
        or actor["temporary_enchant"] != OILS
        or tuple(actor[k] for k in CONSUMABLES)
        != (DEFAULT if mode == "native" else ("disabled",) * 4)
    ):
        raise ValueError("unexpected specialization or consumables")
    uptime(actor["buffs"], 1)
    buffs = [
        b for b in actor["buffs"] + actor["buffs_constant"] if b["name"] == "skyfury"
    ]
    if len(buffs) != int(sky != "off") or any(
        b["spell"] != 462854
        or b["uptime"] != 100
        or b["default_value"] != (0 if sky == "proc" else 2)
        for b in buffs
    ):
        raise ValueError("unexpected Skyfury mastery aura")
    combat = actor["collected_data"]
    stats = combat["buffed_stats"]["stats"]
    result = dict(
        mode=mode,
        sky=sky,
        dps=combat["dps"]["mean"],
        se=combat["dps"]["mean_std_dev"],
        n=N,
        seed=SEED,
        mastery_rating=stats["mastery_rating"],
        mastery_pct=stats["mastery_pct"],
    )
    for hand, label in (("mh", "Main Hand"), ("oh", "Off Hand")):
        procs = [
            p["count"]
            for p in actor.get("procs", [])
            if p["name"] == f"Skyfury ({label})"
        ]
        if len(procs) != int(sky in ("proc", "both")):
            raise ValueError("unexpected Skyfury hand")
        (swings,) = [
            s["num_executes"]
            for s in actor["stats"]
            if s["name"] == f"auto_attack_{hand}"
        ]
        if (
            swings["count"] != N
            or not 0 < swings["mean"] < float("inf")
            or any(not 0 < count < swings["mean"] for count in procs)
        ):
            raise ValueError("invalid Skyfury repeat or swing count")
        result[hand + "_procs"] = sum(procs)
        # Auto-attack executions already include repeats, misses and crits.
        result[hand + "_swings"] = swings["mean"]
    return result


def verify(rows, reference):
    if len(rows) != len(TOGGLES) * 2:
        raise ValueError("unexpected control count")
    for mode in ("raid", "native"):
        group = {r["sky"]: r for r in rows if r["mode"] == mode}
        if group.keys() != TOGGLES.keys():
            raise ValueError("incomplete Skyfury controls")
        if any(
            str(group["both"][k]) != reference[mode][k]
            for k in ("dps", "se", "mastery_rating", "mastery_pct", "n", "seed")
        ):
            raise ValueError("M73 reference drift")
        for key, row in group.items():
            parent = group["proc" if key in ("proc", "both") else "off"]
            if any(
                row[k] != parent[k]
                for k in ("mh_swings", "oh_swings", "mh_procs", "oh_procs")
            ):
                raise ValueError("mastery changed the attack sequence")
            # 2 points x 1.4% per point, after the rating conversion.
            delta = 0.028 if key in ("mastery", "both") else 0
            if row["mastery_rating"] != group["off"]["mastery_rating"] or not isclose(
                row["mastery_pct"], group["off"]["mastery_pct"] + delta, abs_tol=1e-10
            ):
                raise ValueError("incorrect Skyfury mastery conversion")


def measure(root, output, workers):
    binary = Native.ENCHANTS.executable(root)
    Native.ENCHANTS.verify(binary)
    actors, spec, args = settings(root)
    modes = {
        mode: opts for mode, opts in scenarios(args, True) if mode in ("raid", "native")
    }

    def fight(entry):
        mode, sky = entry
        case = dict(spec=spec, changes=[], args=modes[mode] + TOGGLES[sky])
        player = simulate(binary, actors, case, iterations=N, seed=SEED)
        return extract(mode, sky, player)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows = list(pool.map(fight, ((mode, sky) for mode in modes for sky in TOGGLES)))
    path = (
        Path(__file__).resolve().parents[2]
        / "docs/gildra-engine/fury-passive-simc-m73.csv"
    )
    with path.open() as f:
        verify(rows, {r["mode"]: r for r in csv.DictReader(f) if r["case"] == "base"})
    with output.open("w") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=lambda s: Path(s).resolve())
    p.add_argument("output", type=Path)
    p.add_argument("--workers", type=int, choices=(1, 2), default=2)
    measure(**vars(p.parse_args()))
