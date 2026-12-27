"""Measure loss of owned Fury trinkets on the M60 profile, without purchase DPS."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory

from .legacy_effect import cases, simulate
from .market_effects import digest
from .market_set_response import adjust
from .market_thresholds import BUILD, audit, receipts

SPEC = "fury-warrior"
SEED = 172909
FIGHTS = 2000
LOST = 1291726
SLOTS = {
    "trinket1": (270175, "149crit"),
    "trinket2": (270173, "197str"),
}
PLAYER = "373fe0ac6e4493bbeed4ed8d645afe6afb44b493e4c5d567e59e64ad2e7076d3"
M60 = "c82ed8c135a2ad64e5b69fdd5f8aafa4e3f3eb8a64c931f9c2e0304fa708a536"
M61 = "73a5bf380b137bf44bca16660fff6d5ab4842434b3721b0d3472dbcf473e2438"


def validate_scope(rows):
    # The M64 response map is keyed by lost set spells, NOT changed slots.
    # A two-trinket loss may replace its entry only on this exact cohort.
    pairs = 0
    for _, row in rows:
        if row["name"].split(".")[1] != SPEC:
            continue
        slots = sorted(p[0] for p in row["purchases"])
        if LOST not in row["lost"] and not any(s.startswith("TRINKET") for s in slots):
            continue
        if slots != ["TRINKET_1", "TRINKET_2"] or row["lost"] != [LOST]:
            raise ValueError("unmatched trinket and set loss")
        pairs += 1
    return pairs


def check_trial(base, trial, changed):
    gear = base["gear"]
    actual = trial["gear"]
    if (
        not SLOTS.keys() <= gear.keys()
        or set(actual) != set(gear)
        or trial["collected_data"]["buffed_stats"]
        != base["collected_data"]["buffed_stats"]
    ):
        raise ValueError("control changed the stat baseline")
    for slot, item in gear.items():
        if slot in SLOTS:
            if item["id"] != SLOTS[slot][0] or item["gildra_no_item_effects"]:
                raise ValueError("unexpected owned trinket")
        if slot in changed:
            if (
                actual[slot]["id"] != 0
                or not actual[slot]["gildra_no_item_effects"]
                or actual[slot]["gildra_applied_stats_v1"]
                != item["gildra_applied_stats_v1"]
            ):
                raise ValueError("expected stat-only replacement")
        elif actual[slot] != item:
            raise ValueError("unexpected gear change")
    return trial["collected_data"]["dps"]["mean"]


def calibrate(binary, actors, job):
    if digest(binary) != BUILD or job["player"] != PLAYER:
        raise ValueError("unexpected SimC binary or actor")

    def trial(mask):
        changed = [s for i, s in enumerate(SLOTS) if mask & (1 << i)]
        changes = [f"{s}=custom,stats={SLOTS[s][1]}" for s in changed]
        actor = simulate(
            binary, actors, dict(job, changes=changes), iterations=FIGHTS, seed=SEED
        )
        return changed, actor

    with ThreadPoolExecutor(max_workers=2) as pool:
        trials = list(pool.map(trial, range(4)))
    return [
        ("/".join(changed), check_trial(trials[0][1], actor, changed))
        for changed, actor in trials
    ]


def replace_response(rows, base, joint):
    if not (0 < base < math.inf and 0 < joint < math.inf):
        raise ValueError("invalid calibration")
    matches = [r for r in rows if r["spec"] == SPEC and r["lost"] == str(LOST)]
    if len(matches) != 1:
        raise ValueError("missing or duplicate trinket response")
    # Both trinkets disappearing already breaks the weapon/trinket set.
    # Multiplying the old response again would charge twice for the same loss.
    matches[0].update(base=base, disabled=joint, ratio=joint / base)


def run(binary, actors, folder, scores, responses, output):
    # Scores are positional, so verify their corresponding input order as well.
    if digest(scores) != M61 or digest(folder / "rust.candidates.jsonl") != M60:
        raise ValueError("expected M60 stream and M61 scores before set adjustments")
    _, requests = audit(folder)
    if validate_scope(receipts(folder / "rust.candidates.jsonl")) != 80:
        raise ValueError("unexpected pair coverage")
    case = next(c for c in cases(actors, requests.values()) if c["spec"] == SPEC)
    controls = calibrate(binary, actors, case)
    with responses.open() as f:
        rows = list(csv.DictReader(f))
    base = controls[0][1]
    replace_response(rows, base, controls[-1][1])
    output.mkdir(exist_ok=True)
    with (output / "control.csv").open("w") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow("spec seed iterations removed dps ratio".split())
        for changed, dps in controls:
            writer.writerow([SPEC, SEED, FIGHTS, changed, dps, dps / base])
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "responses.csv"
        with path.open("w") as f:
            writer = csv.DictWriter(f, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
        adjust(folder, scores, path, output / "scores.txt")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for arg in "binary actors folder scores responses output".split():
        parser.add_argument(arg, type=lambda s: Path(s).resolve())
    run(**vars(parser.parse_args()))
