"""M75. Compare Venomcursed driver controls and six auction swaps to equipped Fury."""

import argparse
import csv
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory

from .fury_lust_reference import N, SEED
from .fury_rank import retained, score
from .fury_report import write
from .fury_slot_combat import build, profile
from .fury_venom_reference import HOSTS, controls


def inputs(encode, jobs, rows):
    """Match native receipts and disabled drivers before scoring the same loadouts."""
    native = {}
    for r in rows:
        if r["case"] in native:
            raise ValueError("duplicate native case")
        native[r["case"]] = r

    for name, row, _, disabled in jobs:
        r = native.pop(name, None)
        if (
            r is None
            or (int(r["n"]), int(r["seed"])) != (N, SEED)
            or r["realm"] != str(row["realm"])
            or int(r["cost_copper"]) != row["cost"]
            or not 0 < float(r["dps"]) < float("inf")
        ):
            raise ValueError(f"inconsistent native case {name}")

        changes = [(slot, key) for slot, key, *_ in row["parts"]]
        swaps = {
            slot.lower(): (key, str(auction), str(item))
            for slot, key, auction, _, item in row["parts"]
        }
        expected = []
        for slot, (_, _, item) in HOSTS.items():
            active = slot not in disabled and slot not in swaps
            if (
                tuple(r[f"{slot}_{field}"] for field in ("key", "auction", "item"))
                != swaps.get(slot, ("", "", str(item)))
                or int(r[slot + "_active"]) != active
                or not (
                    0 < float(r[slot + "_pct"]) <= 100
                    if active
                    else float(r[slot + "_pct"]) == 0
                )
            ):
                raise ValueError(f"inconsistent native {slot} in {name}")
            expected.append(344 if active else 0)

        # A spell override removes the driver but leaves all item stats intact.
        removed = changes + [(slot.upper(), None) for slot in disabled]
        line = retained(encode(changes), removed, venom=True)
        if list(map(int, line.split()[-2:])) != expected:
            raise ValueError(f"unexpected Rust drivers in {name}")
        yield name, line, float(r["dps"])

    if native:
        raise ValueError("unexpected native cases")


def compare(samples, scores):
    paired = {
        name: (rust, simc)
        for (name, _, simc), rust in zip(samples, scores, strict=True)
    }
    rust_base, simc_base = paired["base"]
    for name, (rust, simc) in paired.items():
        rust_gain = 100 * (rust / rust_base - 1)
        simc_gain = 100 * (simc / simc_base - 1)
        yield dict(
            case=name,
            rust=round(rust, 4),
            simc=round(simc, 4),
            dps_error_pct=round(100 * (rust / simc - 1), 6),
            rust_gain_pct=round(rust_gain, 6),
            simc_gain_pct=round(simc_gain, 6),
            gain_error_pp=round(rust_gain - simc_gain, 6),
        )


def run(root, exe, docs, workers):
    jobs = list(controls(root))
    encode = build(root / "m60/coated.txt", root / "m69/answers.txt")
    with (docs / "fury-venom-simc-m75.csv").open() as f:
        samples = list(inputs(encode, jobs, csv.DictReader(f)))

    with TemporaryDirectory() as tmp:
        actor = Path(tmp) / "actor.simc"
        actor.write_text(profile())
        scores = score(
            exe,
            actor,
            [line for _, line, _ in samples],
            N,
            workers,
            bloodlust=True,
            raid="combined",
        )
    report = list(compare(samples, scores))
    write(docs / "fury-venom-rust-m75.csv", report)
    swaps = [r for r in report if r["case"].endswith("_swap")]
    print(
        "swaps", len(swaps), "gain_mae_pp", mean(abs(r["gain_error_pp"]) for r in swaps)
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("root", "exe", "docs"):
        p.add_argument(arg, type=lambda s: Path(s).resolve())
    p.add_argument("--workers", type=int, default=2)
    run(**vars(p.parse_args()))
