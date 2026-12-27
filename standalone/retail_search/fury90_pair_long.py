"""Fresh long controls on independently chosen and high-error M89 gear pairs."""

import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean

from .fury90_pair_check import candidates, direct
from .fury90_picker import ratios
from .fury90_screen import confirm
from .fury_report import write

N = 2000
NATIVE_SEED = 580433
RUST_SEED = 290321


def short(rows):
    errors = {}
    for row in rows:
        for label in ("new", "old"):
            if not row[label + "_rust"]:
                continue
            key = row[label + "_commands"]
            err = 100 * (
                float(row[label + "_rust"]) / float(row["equipped_rust"])
                - float(row[label + "_simc"]) / float(row["equipped_simc"])
            )
            if errors.setdefault(key, err) != err:
                raise ValueError("inconsistent short result")
    return errors


def sample(errors):
    fixed = set(sorted(errors)[:23])
    worst = set(sorted(errors, key=lambda k: (-abs(errors[k]), k))[:12])
    return {
        key: ("both" if key in fixed & worst else "hash" if key in fixed else "largest")
        for key in sorted(fixed | worst)
    }


def run(root, exe, rust, source, out, workers=6):
    raw = source.read_bytes()
    if (
        sha256(raw).hexdigest()
        != "0dd10af9e476108ec894698078c8574cbded38a85996cb2d9aba0d242ebec126"
    ):
        raise ValueError("unexpected short control")
    errors = short(csv.DictReader(raw.decode().splitlines()))
    labels = sample(errors)
    plans = {
        sha256(json.dumps(plan.commands).encode()).hexdigest(): plan
        for _, pair in candidates(root, exe)
        for plan in pair
    }
    jobs = {plans[k].commands: plans[k] for k in labels}
    out.mkdir(parents=True)
    print("fresh", len(jobs), flush=True)
    checks = confirm(root, out / "native", jobs, N, NATIVE_SEED, workers, overlap=True)
    native = ratios(jobs, checks)
    predicted = direct(out, jobs, rust, workers, N, seed=RUST_SEED)
    rows = []
    for ident, label in labels.items():
        key = plans[ident].commands
        rows.append(
            dict(
                commands=ident,
                sample=label,
                n=N,
                native_seed=NATIVE_SEED,
                rust_seed=RUST_SEED,
                simc=checks[key]["dps"],
                simc_se=checks[key]["se"],
                simc_base=checks[()]["dps"],
                rust=predicted[key],
                rust_base=predicted[()],
                dps_error_pct=100 * (predicted[key] / checks[key]["dps"] - 1),
                short_error_pp=errors[ident],
                error_pp=100 * (predicted[key] / predicted[()] - native[key]),
            )
        )
    write(out / "long.csv", rows)
    for label in ("hash", "largest"):
        group = [r for r in rows if r["sample"] in (label, "both")]
        print(
            label,
            len(group),
            "DPS MAE, gain short, gain long",
            *[
                mean(abs(r[metric]) for r in group)
                for metric in ("dps_error_pct", "short_error_pp", "error_pp")
            ],
            "worst long",
            max(abs(r["error_pp"]) for r in group)
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "exe", "rust", "source", "out"):
        p.add_argument(name, type=lambda s: Path(s).resolve())
    p.add_argument("--workers", type=int, default=6)
    run(**vars(p.parse_args()))
