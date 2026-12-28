"""Measure four Deep Wounds forecasts, then run isolated M70 controls.

BINARY NEW_FOLDER [--simc PATH] runs the one-bin study. --check FOLDER
audits it offline. Use --bins=2 or --bins=4 with --reference ONE_BIN_FOLDER to either
command for a separate phase sensitivity study. It pairs fresh predictions
with and without Deep Wounds against both unchanged external references.
"""

import argparse
import csv
from hashlib import sha256
from pathlib import Path
from statistics import mean
import sys

import check_rotation_report as report
from check_rotation_report import number, require, rows
from measure_fury_rotation import measure
from measure_fury_sudden import manifest
import verify_fury_rotation as base
import verify_fury_wounds as wounds

PREDICTION = "wounds-5.csv"
REFERENCE = "wounds-reference.csv"
BASE = "execute-5.csv"
EXECUTE = report.DEFAULT / "execute"


def run(binary, folder, simc=base.SIMC, bins=1):
    if not sys.platform.startswith("linux"):
        raise RuntimeError("RSS units require Linux")
    folder.mkdir(parents=True, exist_ok=False)
    results = []
    cmd = [binary, "5", "--execute"]
    flags = [] if bins == 1 else [f"--bins={bins}"]
    if bins != 1:
        results.append(measure([*cmd, *flags], folder / BASE))
        report.cases(BASE, (folder / BASE).read_bytes(), bins)
    forecast = folder / PREDICTION
    results.append(measure([*cmd, "--wounds", *flags], forecast))
    wounds.predictions(forecast, bins)
    if bins == 1:
        verifier = Path(wounds.__file__).resolve()
        results.append(
            measure(
                [sys.executable, "-B", verifier, forecast, "--simc", simc],
                folder / REFERENCE,
            )
        )
    with (folder / "measurements.csv").open("x", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=results[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)


def primary(folder):
    records = manifest(folder, [folder / PREDICTION], REFERENCE)
    frozen = wounds.predictions(folder / PREDICTION)
    columns = (
        set(frozen[base.CASES[0]])
        | wounds.OBSERVED
        | {"n", "seconds", "seed", "actor_sha256", "error_pct"}
    )
    references = {}
    for row in rows((folder / REFERENCE).read_bytes(), REFERENCE, columns):
        pair = row["profile"], row["branch"]
        require(pair in frozen and pair not in references, "invalid reference pair")
        text = wounds.actor(*pair)
        require(
            text.count("/136451:1") == 1
            and text.replace("/136451:1", "") == base.actor(*pair, execute=True),
            f"{pair} actor mismatch",
        )
        base.check(
            row,
            **frozen[pair],
            n=str(wounds.N),
            seconds=str(wounds.SECONDS),
            seed=str(base.SEED),
            actor_sha256=sha256(text.encode()).hexdigest(),
        )
        ref = wounds.observed(row, pair)
        error = 100 * (float(row["dps"]) / ref["simc_dps"] - 1)
        require(
            abs(number(row["error_pct"], str(pair)) - error) <= 1e-10,
            f"{pair} signed error",
        )
        references[pair] = ref
    require(references.keys() == frozen.keys(), "incomplete reference")
    return records, frozen, references


def audit(folder, bins=1, reference=None):
    report.audit(EXECUTE)
    original = report.cases(
        "execute-reference.csv", (EXECUTE / "execute-reference.csv").read_bytes()
    )
    if bins == 1:
        records, frozen, refs = primary(folder)
        prior = EXECUTE
    else:
        # The second measured file is also a prediction. No SimC in this mode.
        records = manifest(folder, [folder / BASE], PREDICTION)
        frozen = wounds.predictions(folder / PREDICTION, bins)
        _, _, refs = primary(reference)
        prior = folder
    baseline = report.cases(BASE, (prior / BASE).read_bytes(), bins)
    cases = {}
    for pair in base.CASES:
        p, o = frozen[pair], refs[pair]
        dps = float(p["dps"])
        gain = 100 * (dps / baseline[pair]["dps"] - 1)
        observed_gain = 100 * (o["simc_dps"] / original[pair]["total"] - 1)
        cases[pair] = dict(
            dps=dps,
            **o,
            error_pct=100 * (dps / o["simc_dps"] - 1),
            gain_pct=gain,
            simc_gain_pct=observed_gain,
            gain_error_pp=gain - observed_gain,
            wounds_error=float(p["wounds_dps"]) - o["simc_deep_wounds_dps"],
            ticks_error=float(p["wounds_ticks_per_s"]) - o["simc_wounds_ticks_per_s"],
            uptime_error_pp=100 * (float(p["wounds_uptime"]) - o["simc_wounds_uptime"]),
        )
    return records, cases


def show(records, cases):
    for r in records:
        print(f"{r['file']}  {r['seconds']} с  RSS {r['max_rss_kib']} КиБ")
    print(
        "Профиль, DPS Rust и SimC ± SE, ошибка DPS, прирост Rust и SimC, ошибка прироста"
    )
    for pair, r in cases.items():
        print(
            f"{'/'.join(pair):12} {r['dps']:.3f} {r['simc_dps']:.3f} ± {r['simc_se']:.3f}  "
            f"{r['error_pct']:+.5f}%  {r['gain_pct']:+.5f}%  {r['simc_gain_pct']:+.5f}%  "
            f"{r['gain_error_pp']:+.5f} п.п."
        )
    print("Средняя абсолютная ошибка и максимум")
    for key in (
        "error_pct",
        "gain_error_pp",
        "wounds_error",
        "ticks_error",
        "uptime_error_pp",
    ):
        values = [abs(r[key]) for r in cases.values()]
        print(f"{key}  {mean(values):.7f}  {max(values):.7f}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", nargs="?", type=Path)
    parser.add_argument("folder", nargs="?", type=Path)
    parser.add_argument("--simc", type=Path)
    parser.add_argument("--check", type=Path, metavar="FOLDER")
    parser.add_argument("--bins", type=int, choices=(1, 2, 4), default=1)
    parser.add_argument("--reference", type=Path, metavar="ONE_BIN_FOLDER")
    args = parser.parse_args()
    if (args.bins != 1) != bool(args.reference) or (args.bins != 1 and args.simc):
        parser.error("--bins=2 or --bins=4 requires --reference and never runs SimC")
    if args.check:
        if args.binary or args.folder or args.simc:
            parser.error("--check cannot run executables")
        folder = args.check
    else:
        if not (args.binary and args.folder):
            parser.error("provide BINARY NEW_FOLDER or --check FOLDER")
        folder = args.folder.resolve()
        run(
            args.binary.resolve(), folder, (args.simc or base.SIMC).resolve(), args.bins
        )
    show(*audit(folder, args.bins, args.reference))


if __name__ == "__main__":
    main()
