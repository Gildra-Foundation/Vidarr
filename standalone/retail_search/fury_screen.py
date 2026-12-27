"""Run native SimC profilesets for exact Fury auction replacements."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import math
import os
import subprocess
import tempfile
import time
from .market_effects import digest
from .market_thresholds import BUILD
from .ring_replay import encode

SQUISH_BUILD = "acde947464cb307004c8e58128a89e513e02bdbc7c16bb2eef3756854e758771"


def offers(folder, stream):
    catalog = {}
    for path in folder.glob("*.fury-warrior.input.json"):
        for v in json.loads(path.read_bytes())["variants"]:
            catalog[path.name.removesuffix(".input.json"), v["key"]] = v["change"]
    with stream.open() as f:
        for line in f:
            if ".fury-warrior" not in line:
                continue
            name, realm, key, item, lots, allowed = json.loads(line)
            v = catalog[name, key]
            if item != v["itemId"] or not lots or not allowed:
                raise ValueError("invalid candidate")
            lot = min(lots, key=lambda x: (x[1], x[0]))
            if not all(a > 0 and 0 < c <= 12500000 and q >= 1 for a, c, q in lots):
                raise ValueError("invalid lot")
            for raw, remove, lost, gained in allowed:
                if remove:
                    raise ValueError("unexpected offhand removal")
                slot = (
                    raw.lower()
                    .replace("finger_", "finger")
                    .replace("trinket_", "trinket")
                )
                value = encode(v)
                if slot.startswith("trinket"):
                    value = value.removeprefix("gildra_candidate")
                yield f"{slot}={value}", [realm, key, lot, raw, item, lost, gained]


def run(binary, actor, output, jobs, n, seed, workers, *, squish=False):
    build = SQUISH_BUILD if squish else BUILD
    if digest(binary) != build:
        raise ValueError("wrong binary")
    args = json.loads((actor / "plans.json").read_bytes())["args"][1:]
    args = [
        {
            "iterations=100": f"iterations={n+1}",
            "deterministic=1": "deterministic=1" if squish else "deterministic=0",
        }.get(x, x)
        for x in args
    ]
    header = [
        str(actor / "armory.simc"),
        *args,
        f"seed={seed}",
        "profileset_metric=dps",
    ]
    fingerprint = [
        digest(actor / k)
        for k in (
            "character.json",
            "equipment.json",
            "specializations.json",
            "armory.simc",
        )
    ]
    output.mkdir(exist_ok=True, parents=True)
    start = time.monotonic()

    # In deterministic mode sim_t::reset() replaces the reported seed on each
    # iteration. Check it against a separate baseline with the same input seed.
    expected_seed = seed
    if squish:
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(
                [binary, *header[:-1]],
                cwd=tmp,
                capture_output=True,
                timeout=300,
                check=True,
            )
            control = json.loads((Path(tmp) / "report.json").read_bytes())["sim"]
        expected_seed = control["options"]["seed"]
        expected_dps = control["players"][0]["collected_data"]["dps"]["mean"]

    def batch(rows):
        lines = header + [
            f'profileset."job{i}"+={c}'
            for i, changes in enumerate(rows)
            for c in changes
        ]
        key = sha256(json.dumps([build, fingerprint, lines]).encode()).hexdigest()
        dest = output / (key + ".json")
        if dest.exists():
            values = json.loads(dest.read_bytes())
            if [tuple(r[0]) for r in values] != rows or any(
                not 0 < r[1] < math.inf
                or not 0 < r[2] < math.inf
                or (squish and r[2] != expected_dps)
                for r in values
            ):
                raise ValueError("invalid cached profileset")
            return values
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "batch.simc"
            path.write_text("\n".join(lines) + "\n")
            result = subprocess.run(
                [binary, path],
                cwd=tmp,
                capture_output=True,
                timeout=300,
                env=dict(
                    os.environ, GILDRA_SIMC_BATCH_SINGLE_INIT="1" if squish else "0"
                ),
            )
            if result.returncode or not (Path(tmp) / "report.json").exists():
                if len(rows) > 1:
                    k = len(rows) // 2
                    return batch(rows[:k]) + batch(rows[k:])
                return [[rows[0], None, None, result.stderr.decode()[-500:]]]
            sim = json.loads((Path(tmp) / "report.json").read_bytes())["sim"]
        base = sim["players"][0]["collected_data"]["dps"]
        data = {r["name"]: r for r in sim["profilesets"]["results"]}
        if (
            base["count"] != n
            or sim["options"]["seed"] != expected_seed
            or (squish and base["mean"] != expected_dps)
            or len(data) != len(rows)
        ):
            raise ValueError("unexpected sample")
        values = []
        for i, row in enumerate(rows):
            r = data[f"job{i}"]
            if r["iterations"] != n + 1 or not 0 < r["mean"] < math.inf:
                raise ValueError("invalid dps")
            values.append([row, r["mean"], base["mean"], r["mean_stddev"]])
        dest.write_text(json.dumps(values))
        return values

    tasks = list(dict.fromkeys(map(tuple, jobs)))
    size = max(1, min(64, math.ceil(len(tasks) / workers)))
    with ThreadPoolExecutor(max_workers=workers) as pool, (
        output / "scores.jsonl"
    ).open("w") as f:
        count = errors = 0
        for rows in pool.map(
            batch, [tasks[i : i + size] for i in range(0, len(tasks), size)]
        ):
            for r in rows:
                print(json.dumps(r), file=f)
                errors += r[1] is None
            f.flush()
            count += len(rows)
            print(
                count,
                len(tasks),
                errors,
                round(time.monotonic() - start, 3),
                flush=True,
            )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("binary", "actor", "output", "folder", "stream"):
        p.add_argument(arg, type=lambda s: Path(s).resolve())
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--n", type=int, default=20)
    p.add_argument("--seed", type=int, default=171001)
    p.add_argument("--squish", action="store_true")
    a = p.parse_args()
    run(
        a.binary,
        a.actor,
        a.output,
        ([s] for s, _ in offers(a.folder, a.stream)),
        a.n,
        a.seed,
        a.workers,
        squish=a.squish,
    )
