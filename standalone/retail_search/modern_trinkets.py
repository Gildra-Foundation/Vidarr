"""Rebuild one offline paired trinket comparison in a fresh scratch directory."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
from time import perf_counter

from .trinket_replay import run

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "apps/web"
SNAPSHOTS = ("eu-20261225-0022", "us-20261225-0018")


def compare(snapshot, work):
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

    def simulate(stage):
        for spec in (72, 251):
            run(binary, source, work, spec, stage)

    mode = "tarot" if env.get("GILDRA_TAROT_CONTROL") else "base"
    if env.get("GILDRA_SCALED_TRINKETS") in ("1", "legacy"):
        if mode != "tarot":
            raise ValueError("scaled replay requires the M37 Tarot control")
        mode = "legacy" if env["GILDRA_SCALED_TRINKETS"] == "legacy" else "scaled"
    start = perf_counter()
    shutil.copyfile(
        archive / "trinkets/trinket.references.json", work / "trinket.references.json"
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
        print(label, perf_counter() - start, flush=True)

    # Freeze and remeasure distinct finalists before exhaustive data exists.
    branch("shortlist", "screen", ("guard", "fill", "selected"))
    branch("exhaustive", "full", ("oracle",))
    simulate("trace")
    web("modern-base", "pack", mode)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("snapshot", choices=SNAPSHOTS)
    p.add_argument("work", type=Path)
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
    compare(args.snapshot, args.work)
