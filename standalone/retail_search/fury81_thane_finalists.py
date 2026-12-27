"""Rescore all bounded M81 purchases and compare known finalists on identical inputs."""

import argparse
import csv
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import resource
import subprocess
from time import perf_counter

from .fury81_combat import SEED, SEED_SCREEN
from .fury81_confirm import finalists
from .fury81_probe import PROFILE, report_name
from .fury81_screen import commands, plans, N
from .fury81_stats import METADATA, SOURCE, encode, reference
from .fury81_thane import TRIALS, STEM
from .fury_build import Native
from .fury_report import write

SCREEN = "14d54cd4217dc96073d9dc175544c30a6c2b9d616d5b5947fb8254056c5eb50e"
CONFIRM = "1e3b4470713eb24fdcbd7c0294c094668c3176844673e94ed6498a7ab81c7ea6"


def verified(path, digest):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError(f"unverified {path.name}")
    return list(map(json.loads, raw.splitlines()))


def aggregate(row, items, owned):
    gear = owned.copy()
    seen = set()
    for part in row["parts"]:
        slot = report_name(part["slot"])
        key = json.dumps(part["change"], sort_keys=True)
        item = items[key]
        if (
            slot not in owned
            or slot in seen
            or not item["gildra_no_item_effects"]
            or item["set_id"]
            or item["id"] != part["change"]["itemId"]
            or item["ilevel"] != part["level"]
        ):
            raise ValueError("unverified replacement")
        gear[slot] = item
        seen.add(slot)
    return encode(gear, "full")


def batch(exe, inputs, n, seed):
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    start = perf_counter()
    text = subprocess.check_output(
        [exe, PROFILE, str(seed), str(n)],
        input="".join(inputs.values()),
        text=True,
        timeout=300,
    )
    elapsed = perf_counter() - start
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    cpu = (after.ru_utime + after.ru_stime) - (before.ru_utime + before.ru_stime)
    print(f"Rust {len(inputs)} rows x {n}: {elapsed:.3f}s elapsed, {cpu:.3f}s CPU")
    totals = [s.split() for s in text.splitlines() if s.startswith("total ")]
    results = {}
    for key, (_, value, error, count) in zip(inputs, totals, strict=True):
        dps, se = float(value), float(error)
        if int(count) != n or not 0 < dps < float("inf") or not 0 <= se < float("inf"):
            raise ValueError("invalid result")
        results[key] = dict(dps=dps, se=se)
    return results


def compare(reference, short, long):
    if set(reference) != set(long) or not reference.keys() <= short.keys():
        raise ValueError("missing comparable sample")
    rows = []
    for key, ref in reference.items():
        gain = 100 * (ref["dps"] / reference[()]["dps"] - 1)
        row = dict(
            command_sha256=(
                sha256(json.dumps(key, separators=(",", ":")).encode()).hexdigest()
                if key
                else "owned"
            ),
            slots="+".join(s.split("=")[0] for s in key),
            simc=round(ref["dps"], 4),
            simc_se=round(ref["se"], 4),
            simc_gain=round(gain, 6),
        )
        for mode, model in (("short", short), ("long", long)):
            value = model[key]["dps"]
            row[mode] = round(value, 4)
            row[mode + "_se"] = round(model[key]["se"], 4)
            row[mode + "_error_pct"] = round(100 * (value / ref["dps"] - 1), 6)
            row[mode + "_gain_error_pp"] = round(
                100 * (value / model[()]["dps"] - 1) - gain, 6
            )
        rows.append(row)
    return rows


def rankings(groups, controls, ref, short, long):
    results = []
    for (market, checked), ctl in zip(groups, controls, strict=True):

        def order(rows, data):
            return sorted(
                rows, key=lambda r: (-data[commands(r)]["dps"], r["cost"], commands(r))
            )

        native = order(checked, ref)
        winner = native[0]
        if (market["snapshot"], market["realm"]) != (
            ctl["snapshot"],
            int(ctl["realm"]),
        ) or sha256(json.dumps(winner, sort_keys=True).encode()).hexdigest() != ctl[
            "receipt"
        ]:
            raise ValueError("mismatched winner")
        screened = order(market["rows"], short)
        available = {commands(r) for r in native}
        overlap = len(available.intersection(commands(r) for r in screened[:5]))
        results.append(
            dict(
                snapshot=market["snapshot"],
                realm=market["realm"],
                rows=len(screened),
                simc_gap=round(
                    ref[commands(winner)]["dps"] - ref[commands(native[1])]["dps"], 3
                ),
                winner_rank_short=screened.index(winner) + 1,
                checked_in_short_top5=overlap,
                winner_rank_long_within_checked=order(checked, long).index(winner) + 1,
                receipt=ctl["receipt"],
            )
        )
    return results


def run(root, folder, native, exe, out):
    binary = Native.ENCHANTS.executable(root)
    Native.ENCHANTS.verify(binary)
    owned, _ = reference(binary, (), "bare")
    markets = plans(folder)
    groups = list(finalists(markets, verified(native / "screen.jsonl", SCREEN)))
    controls = verified(native / "confirm.jsonl", CONFIRM)
    ref = {tuple(r["commands"]): r for r in controls}
    if (
        set(ref) != {()} | {commands(r) for _, rows in groups for r in rows}
        or len(ref) != len(controls)
        or any(
            r["seed"] != SEED
            or r["n"] != TRIALS
            or not 0 < r["dps"] < float("inf")
            or not isfinite(r["se"])
            for r in controls
        )
    ):
        raise ValueError("missing native finalists")
    items = {
        json.dumps(r["change"], sort_keys=True): r["item"]
        for r in verified(folder / "metadata.jsonl", METADATA)
        if "item" in r
    }
    inputs = {(): encode(owned, "full")}
    for market in markets:
        for row in market["rows"]:
            values = aggregate(row, items, owned)
            if inputs.setdefault(commands(row), values) != values:
                raise ValueError("ambiguous equipment")
    short = batch(exe, inputs, N, SEED_SCREEN)
    long = batch(exe, {k: inputs[k] for k in ref}, TRIALS, SEED)
    with SOURCE.open() as f:
        winners = rankings(groups, csv.DictReader(f), ref, short, long)
    out.mkdir(exist_ok=True, parents=True)
    write(out / (STEM + "-finalists.csv"), compare(ref, short, long))
    write(out / (STEM + "-ranking.csv"), winners)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for key in ("root", "folder", "native", "exe", "out"):
        p.add_argument(key, type=lambda s: Path(s).resolve())
    run(**vars(p.parse_args()))
