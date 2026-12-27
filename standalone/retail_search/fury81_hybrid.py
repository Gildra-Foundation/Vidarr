"""Diagnostic 81 Thane screen. Unsupported changes force full native confirmation."""

import json
from math import isfinite
import subprocess

from .fury81_combat import SEED, SEED_SCREEN
from .fury81_probe import PROFILE
from .fury81_screen import N
from .fury81_stats import reference
from .fury81_thane import TRIALS
from .fury81_thane_finalists import aggregate

SLOTS = frozenset(("shoulder", "neck", "chest", "wrist", "feet", "finger1", "finger2"))


def accepts(gear):
    trinket = gear["trinket1"]
    return (
        len(gear) == 16
        and trinket["id"] == 251883
        and trinket["ilevel"] == 133
        and trinket["gildra_item_spells_v1"] == [1253327, 1, 0, -1, -1]
        and trinket["gildra_item_handlers_v1"] == [1253327, 0, 0, 0]
        and all(
            (slot == "trinket1" or item["gildra_no_item_effects"] is True)
            and item["set_id"] == 0
            and item["unknown_bonus_count"] == 0
            for slot, item in gear.items()
        )
    )


def partition(jobs, metadata, gear):
    inputs = {}
    failures = {}
    try:
        trusted = accepts(gear)
    except (KeyError, TypeError):
        trusted = False
    if not trusted:
        return {}, dict.fromkeys(jobs, "retained effect")
    for key, row in jobs.items():
        try:
            if any(p["slot"] not in SLOTS for p in row["parts"]):
                raise ValueError("outside verified slots")
            for part in row["parts"]:
                item = metadata[json.dumps(part["change"], sort_keys=True)]
                if (
                    item["gildra_no_item_effects"] is not True
                    or item["unknown_bonus_count"]
                    or not item["content_tuning_known"]
                    or not item["redirected_stats_known"]
                ):
                    raise ValueError("unverified replacement metadata")
            entry = aggregate(row, metadata, gear)
            if entry.split()[3] != "true":
                raise ValueError("plate lost")
        except (ValueError, KeyError, TypeError) as error:
            failures[key] = str(error)
        else:
            inputs[key] = entry
    return inputs, failures


def calculate(exe, inputs, n, seed):
    data = subprocess.check_output(
        [exe, PROFILE, str(seed), str(n), "--looming-darkness"],
        input="".join(inputs.values()),
        text=True,
        timeout=240,
    )
    totals = [s.split() for s in data.splitlines() if s.startswith("total ")]
    trinket = [s.split() for s in data.splitlines() if s.startswith("darkness ")]
    results = {}
    for key, (_, value, error, count), (_, procs, uptime) in zip(
        inputs, totals, trinket, strict=True
    ):
        dps, se = float(value), float(error)
        if (
            int(count) != n
            or not 0 < dps < float("inf")
            or not 0 <= se < float("inf")
            or not 0 <= float(uptime) <= 120000
            or not (isfinite(float(procs)) and float(procs) >= 0)
        ):
            raise ValueError("invalid Thane score")
        results[key] = dict(
            dps=dps, se=se, n=n, seed=seed, procs=float(procs), active_ms=float(uptime)
        )
    return results


def grouped(exe, inputs):
    # The Thane CLI restarts each fight from the same seed and trial.
    # Exact equality of its *entire* actor line is sufficient after partition.
    # Never substitute a representative in native confirmation.
    lines = list(dict.fromkeys(inputs.values()))
    scores = {}
    for i in range(0, len(lines), 512):
        batch = {line: line for line in lines[i : i + 512]}
        scores.update(calculate(exe, batch, N, SEED_SCREEN))
    return {key: scores[line] for key, line in inputs.items()}


def predict(binary, exe, jobs, metadata, out, *, group=False):
    gear, _ = reference(binary, (), "bare")
    inputs, failures = partition(jobs, metadata, gear)
    scores = {}
    if inputs:
        try:
            # One long estimate of equipped DPS. A common denominator never
            # decides order or substitutes for mandatory native confirmation.
            base = calculate(
                exe, {(): aggregate(dict(parts=[]), metadata, gear)}, TRIALS, SEED
            )[()]
            if group:
                print(
                    "Thane inputs",
                    len(inputs),
                    "distinct",
                    len(set(inputs.values())),
                    flush=True,
                )
                scores = grouped(exe, inputs)
            else:
                scores = calculate(exe, inputs, N, SEED_SCREEN)
            (out / "rust-owned.json").write_text(json.dumps(base))
        except (ValueError, OSError, subprocess.SubprocessError) as error:
            failures.update(dict.fromkeys(inputs, type(error).__name__))
            scores = {}
    with (out / "screen.jsonl").open("x") as f:
        for key in jobs:
            record = (
                scores[key] if key in scores else dict(native_required=failures[key])
            )
            print(json.dumps(dict(commands=key, **record)), file=f)
    return scores, set(failures)
