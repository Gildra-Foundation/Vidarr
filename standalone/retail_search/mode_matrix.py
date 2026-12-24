"""Reproduce the six external screens without treating failed specs as purchases."""

import argparse
import json
from pathlib import Path
from .market_probe import run
from .mode_report import merge, SEEDS, ROOT
from .starter_probe import run as controls


def matrix(binary, profiles, out):
    out.mkdir(exist_ok=True, parents=True)
    controls(binary, profiles, out)
    for mode, seed in SEEDS.items():
        run(
            argparse.Namespace(
                simc=binary,
                profiles=profiles / "MID2",
                market=ROOT / "ring_market.json",
                output=out / f"{mode}-roster.json",
                encounter=mode,
                seed=seed,
                include_mid1=True,
                separate_baseline=True,
                samples=50,
            )
        )
        data = merge(binary, profiles, out, mode)
        (out / f"modes_{mode}.json").write_text(
            json.dumps(data, allow_nan=False, indent=2) + "\n"
        )
        yield mode, [k for k, r in data["results"].items() if r["status"] != "measured"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for arg in ("simc", "profiles", "output"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    failed = dict(
        matrix(args.simc.resolve(), args.profiles.resolve(), args.output.resolve())
    )
    print(json.dumps(failed))
    if any(failed.values()):
        raise SystemExit(1)
