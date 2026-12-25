"""Rebuild one offline paired trinket comparison in a fresh scratch directory."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from time import perf_counter

from .trinket_replay import run
from .native_cache import PHASES, IncompleteCoverage

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "apps/web"
HOLDOUT = "eu-20261225-0622"
SNAPSHOTS = ("eu-20261225-0022", "us-20261225-0018", HOLDOUT)


def check_repeat(cold, warm):
    rows = {}
    for spec in (72, 251):
        for stage in sorted(PHASES | {"selected", "oracle"}):
            name = f"trinkets-{spec}.{stage}.json"
            before, after = [
                json.loads((root / name).read_bytes()) for root in (cold, warm)
            ]
            calls = before.pop("simulations")
            if before.pop("cacheHits", 0):
                raise ValueError(f"{name} baseline was already warm")
            expected = calls if stage in PHASES else 0
            if (
                after.pop("cacheHits") != expected
                or after.pop("simulations") != calls - expected
                or before != after
            ):
                raise ValueError(f"{name} cache or score mismatch")
            rows[name] = dict(cold=calls, hits=expected, live=calls - expected)
    return rows


def adaptive_pass(simulate, web):
    # Probe every profile before committing to a single selection strategy.
    try:
        for stage in ("full", "retained-full"):
            simulate(stage, cache_only=True)
    except IncompleteCoverage:
        for stage in ("screen", "retained-screen"):
            simulate(stage)
        stages = ("guard", "fill", "selected")
    else:
        stages = ("oracle",)
    for stage in stages:
        web("trinket-combat", stage)
        simulate(stage)
    return stages[-1]


def compare(snapshot, work, repeat_from=None, adaptive=False):
    binary = Path(os.environ["GILDRA_ROTATION_SIMC"]).resolve(strict=True)
    source = Path(os.environ["SIMC_SOURCE"]).resolve(strict=True)
    archive = WEB / "tests/auction/completion/fixtures" / snapshot
    work = work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    if any(work.iterdir()):
        raise ValueError("use a fresh directory to prevent mixing stages")
    env = dict(
        os.environ,
        GILDRA_REGION_ARCHIVE=str(archive),
        GILDRA_REGION_REPLAY=str(work),
        GILDRA_ROTATION_SIMC=str(binary),
    )

    def web(script, stage, *args):
        subprocess.run(
            [
                "node",
                "--experimental-transform-types",
                "--no-warnings",
                "--import",
                "./tests/auction/resolve.mjs",
                "scripts/replay-auction-" + script + ".mjs",
                stage,
                *args,
            ],
            cwd=WEB,
            env=env,
            check=True,
        )

    def simulate(stage, *, cache_only=False):
        for spec in (72, 251):
            # A new snapshot gets an independent, uncached reference pass.
            allow_cache = snapshot != HOLDOUT or stage in (
                "screen",
                "retained-screen",
                "guard",
                "fill",
            )
            run(
                binary,
                source,
                work,
                spec,
                stage,
                allow_cache=allow_cache,
                cache_only=cache_only,
            )

    mode = "tarot" if env.get("GILDRA_TAROT_CONTROL") else "base"
    if env.get("GILDRA_SCALED_TRINKETS") in ("1", "legacy"):
        if mode != "tarot":
            raise ValueError("scaled replay requires the M37 Tarot control")
        mode = "legacy" if env["GILDRA_SCALED_TRINKETS"] == "legacy" else "scaled"
    if snapshot == HOLDOUT:
        if mode != "legacy" or repeat_from:
            raise ValueError("holdout requires legacy mode and a fresh reference pass")
        mode = "holdout"
    start = perf_counter()
    if repeat_from:
        if not env.get("GILDRA_TRINKET_CACHE"):
            raise ValueError("repeat requires the populated GILDRA_TRINKET_CACHE")
        # Carry over immutable metadata only. Rebuild all price and finalist
        # decisions without exposing any previous scores to the planner.
        for name in (
            "trinket.references.json",
            "trinket.scores.json",
            "frost-trinket.scores.json",
            "trinketrefs.scores.json",
            "frost-trinketrefs.scores.json",
            "trinkets-72.effects.json",
            "trinkets-251.effects.json",
        ):
            shutil.copyfile(repeat_from / name, work / name)
    else:
        shutil.copyfile(
            archive / "trinkets/trinket.references.json",
            work / "trinket.references.json",
        )
        web("trinkets", "prepare")
        subprocess.run(
            [
                "go",
                "test",
                "./internal/rotationlab",
                "-run",
                "^TestTrinketMetadata$",
                "-count=1",
            ],
            cwd=ROOT / "backend",
            env=env,
            check=True,
        )
        simulate("effects")
    web("trinkets", "plan")
    print("prepared", perf_counter() - start, flush=True)

    def branch(label, first, stages):
        start = perf_counter()
        simulate(first)
        simulate("retained-" + first)
        for stage in stages:
            web("trinket-combat", stage)
            simulate(stage)
        elapsed = perf_counter() - start
        print(label, elapsed, flush=True)
        return elapsed

    if adaptive:
        final = adaptive_pass(simulate, web)
        web("trinket-combat", "finish-" + final)
        report = dict(final=final, seconds=perf_counter() - start)
        (work / "adaptive.json").write_text(json.dumps(report, indent=2) + "\n")
        print(report, flush=True)
        return
    # Freeze and remeasure distinct finalists before exhaustive data exists.
    short = branch("shortlist", "screen", ("guard", "fill", "selected"))
    full = branch("exhaustive", "full", ("oracle",))
    if repeat_from:
        report = dict(
            shortlist=short,
            exhaustive=full,
            measurements=check_repeat(repeat_from, work),
        )
        (work / "repeat.json").write_text(json.dumps(report, indent=2) + "\n")
        return
    simulate("trace")
    web("modern-base", "pack", mode)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("snapshot", choices=SNAPSHOTS)
    p.add_argument("work", type=Path)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--repeat-from", type=Path)
    mode.add_argument(
        "--adaptive-from",
        type=Path,
        help="reuse metadata, probe exact coverage and run one selection path",
    )
    args = p.parse_args()
    subprocess.run(
        [
            sys.executable,
            ROOT / "infra/simc/verify-modern-base.py",
            os.environ["SIMC_SOURCE"],
            "--after",
            os.environ["GILDRA_ROTATION_SIMC"],
        ],
        check=True,
    )
    compare(
        args.snapshot,
        args.work,
        args.repeat_from or args.adaptive_from,
        adaptive=args.adaptive_from is not None,
    )
