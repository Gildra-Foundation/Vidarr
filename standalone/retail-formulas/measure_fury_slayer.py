"""Measure Slayer with Sudden Death on healthy and wounded targets.

Use BINARY NEW_FOLDER to freeze both predictions before the independent
reference. Use --check FOLDER to audit saved files without running SimC.
Add --demise to both commands for the extra Imminent Demise talent.
"""

import argparse
import csv
from dataclasses import replace
from hashlib import sha256
from math import fsum, isclose
from pathlib import Path
from statistics import mean
import sys

from check_rotation_report import check_rage, executioner, number, require, rows, schema
from measure_fury_rotation import measure
from measure_fury_sudden import MANIFEST, OBSERVED, manifest
import verify_fury_rotation as base
import verify_fury_sudden as sudden

HEALTH = (100, 15)
REFERENCE = "slayer-reference.csv"
# Pinned Live tree. Starting from the Slayer control, select full-rank
# node 90430 (112301) and, for the second build, node 94788 (117385).
TALENTS = {
    False: "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAAYAAYMGGbDDGgxAAAAAACABgNAAAAAAAAA",
    True: "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAAYAAYMGGbDDGgxAAAAGAQAIAsBAAAAAAAA",
}
SOURCES = {
    **sudden.SOURCES,
    "lightning": (*sudden.SOURCES["lightning"], base.EXECUTE_LIGHTNING),
}
METRICS = OBSERVED | {
    key for key in schema(True, True, SOURCES) if key.startswith("simc_")
}


def control(health, demise):
    require(health in HEALTH, "unexpected target health")
    return replace(
        sudden.CONTROL,
        health=health,
        talents=TALENTS[demise],
        slayer_entries=(117411, 117385) if demise else (117411,),
        extra_auras=("imminent_demise",) if demise else (),
    )


def actor(profile, health, demise):
    return base.actor(
        profile, "slayer", heroes=True, execute=True, control=control(health, demise)
    )


def validate_prediction(r, label, health, demise):
    require(
        all(v >= 0 for v in r.values())
        and r["dps"] > 0
        and 0 < r["states"] <= r["links"]
        and r["residual"] <= 1e-10
        and max(r["enrage"], r["idle"]) <= 1,
        f"{label} invalid state",
    )
    for k in SOURCES:
        active = k not in ("tc", "lightning")
        require((r[f"{k}_dps"] > 0) == active, f"{label} {k} damage")
        if k != "auto":
            require((r[f"{k}_per_s"] > 0) == active, f"{label} {k} rate")
    require(
        abs(fsum(r[f"{k}_dps"] for k in SOURCES) - r["dps"]) <= 5.01e-6,
        f"{label} damage total",
    )
    check_rage(r, label)
    executioner(r, label, False, True)
    sd, used, casts = r["sd_per_s"], r["sd_consumed_per_s"], r["execute_per_s"]
    require(
        0 < r["sd_uptime"] <= 1
        and 0 < used <= min(sd, casts) + 1e-8
        and (health != 100 or abs(used - casts) <= 1e-8)
        and 0 < r.get("sd_rppm_per_s", sd) <= r["sd_tries_per_s"] + 1e-8,
        f"{label} Sudden Death rates",
    )
    if demise:
        require(
            abs(r["demise_per_s"] - r["slayer_per_s"] / 3) <= 1e-8
            and abs(sd - r["sd_rppm_per_s"] - r["demise_per_s"]) <= 1.51e-8,
            f"{label} Imminent Demise rate",
        )


def predictions(folder, demise, *, prefix="slayer", bins=1):
    fields = schema(False, True, SOURCES) | sudden.SD
    if demise:
        fields.update(("sd_rppm_per_s", "demise_per_s"))
    if bins != 1:
        fields.add("weapon_bins")
    frozen = {}
    for health in HEALTH:
        path = folder / f"{prefix}-{health}.csv"
        data = path.read_bytes()
        digest = sha256(data).hexdigest()
        for row in rows(data, path.name, fields):
            if bins != 1:
                base.check(row, weapon_bins=str(bins))
            profile = row["profile"]
            key = (health, profile)
            label = f"{path.name} {profile}"
            require(
                profile in base.PROFILES and key not in frozen, f"{label} invalid pair"
            )
            base.check(
                row,
                branch="slayer",
                grid="Five",
                heroes="1",
                execute_phase=str(int(health == 15)),
            )
            r = {
                k: number(v, label)
                for k, v in row.items()
                if k not in ("profile", "branch", "grid")
            }
            validate_prediction(r, label, health, demise)
            frozen[key] = dict(
                row,
                health_pct=health,
                demise=int(demise),
                execute_cost=r["execute_spend"] / r["execute_per_s"],
                prediction_sha256=digest,
            )
    require(len(frozen) == len(HEALTH) * len(base.PROFILES), "incomplete forecasts")
    return frozen


def compare(folder, binary, demise, *, iterations=300):
    frozen = predictions(folder, demise)
    base.verify_binary(binary)
    for (health, profile), row in frozen.items():
        text = actor(profile, health, demise)
        report = base.native(binary, text, iterations, 1200)
        obs = sudden.reference(
            report, profile, "slayer", iterations, 1200, control(health, demise)
        )
        yield dict(
            **row,
            **obs,
            n=iterations,
            seconds=1200,
            seed=base.SEED,
            actor_sha256=sha256(text.encode()).hexdigest(),
            error_pct=100 * (float(row["dps"]) / obs["simc_dps"] - 1),
        )


def observed(row, health, demise, label):
    fields = METRICS.copy()
    # With a wounded target Execute is legal even without the aura.
    # Only 445606 lets us count actual stack consumption in that case.
    if health == 15 and not demise:
        require(row["simc_sd_consumed_per_s"] == "", f"{label} unknown stack count")
        fields.remove("simc_sd_consumed_per_s")
    obs = {k: number(row[k], label) for k in fields}
    require(
        all(v >= 0 for v in obs.values())
        and obs["simc_dps"] > 0
        and obs["simc_enrage_fraction"] <= 1,
        f"{label} invalid reference",
    )
    executioner(obs, label, True, True)
    total = 0.0
    for key, names in SOURCES.items():
        for name in names:
            dps = obs[f"simc_{name}_dps"]
            rate = obs[f"simc_{name}_per_s"]
            active = key not in ("lightning", "tc")
            if key == "rampage" and health == 15 and rate == 0:
                active = False
            require(
                (rate > 0) == active and (dps > 0) == active,
                f"{label} reference {name}",
            )
            total += dps
    require(isclose(total, obs["simc_dps"], abs_tol=1e-7), f"{label} reference damage")
    casts = obs["simc_execute_per_s"]
    triggers = obs["simc_sd_per_s"]
    used = obs.get("simc_sd_consumed_per_s")
    require(
        obs["simc_sd_refresh_per_s"] < triggers
        and 0 < obs["simc_sd_uptime"] <= 1
        and (used is None or 0 < used <= min(casts, triggers) + 1e-10)
        and (health != 100 or isclose(used, casts)),
        f"{label} reference Sudden Death",
    )
    spend = obs["simc_execute_spend"]
    require(
        20 - 1e-7 <= obs["simc_execute_cost"] <= 40 + 1e-7
        and 20 - 1e-7 <= obs["simc_execute_cost_with_warmup"] <= 40 + 1e-7
        and isclose(spend, casts * obs["simc_execute_cost"])
        and isclose(obs["simc_spent"], spend + 80 * obs["simc_rampage_per_s"]),
        f"{label} reference rage",
    )
    return obs


def audit(folder, demise=False):
    files = [folder / f"slayer-{h}.csv" for h in HEALTH]
    records = manifest(folder, files, REFERENCE)
    return records, audit_reference(folder, demise, folder / REFERENCE, 300)


def audit_reference(folder, demise, reference, iterations):
    # A larger external sample must still match the original Rust forecasts.
    frozen = predictions(folder, demise)
    fields = (
        set(next(iter(frozen.values())))
        | METRICS
        | {"actor_sha256", "n", "seconds", "seed", "error_pct"}
    )
    cases = {}
    for row in rows(reference.read_bytes(), reference.name, fields):
        health, profile = int(row["health_pct"]), row["profile"]
        key = health, profile
        label = f"{health}% {profile}"
        require(key in frozen and key not in cases, f"{label} invalid pair")
        require(
            all(row[k] == str(v) for k, v in frozen[key].items()),
            f"{label} frozen prediction mismatch",
        )
        base.check(
            row,
            n=str(iterations),
            seconds="1200",
            seed=str(base.SEED),
            actor_sha256=sha256(actor(profile, health, demise).encode()).hexdigest(),
        )
        obs = observed(row, health, demise, label)
        error = 100 * (float(row["dps"]) / obs["simc_dps"] - 1)
        require(
            abs(number(row["error_pct"], label) - error) <= 1e-10,
            f"{label} signed error",
        )
        cases[key] = dict(
            **obs,
            error_pct=error,
            **{
                k: float(row[k])
                for k in frozen[key]
                if k not in ("grid", "branch", "profile", "prediction_sha256")
            },
        )
    require(cases.keys() == frozen.keys(), "missing references")
    return cases


def write(stream, records):
    writer = csv.DictWriter(stream, fieldnames=records[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)


def run(binary, folder, simc=base.SIMC, demise=False):
    if not sys.platform.startswith("linux"):
        raise RuntimeError("RSS units require Linux")
    folder.mkdir(parents=True, exist_ok=False)
    records = []
    flags = ["--demise"] if demise else []
    for h in HEALTH:
        phase = ["--execute"] if h == 15 else []
        cmd = [binary, "5", "--slayer-only", "--heroes", "--sudden", *phase, *flags]
        records.append(measure(cmd, folder / f"slayer-{h}.csv"))
    predictions(folder, demise)
    command = [
        sys.executable,
        "-B",
        Path(__file__).resolve(),
        "--reference",
        folder,
        "--simc",
        simc,
        *flags,
    ]
    records.append(measure(command, folder / REFERENCE))
    with (folder / MANIFEST).open("x", newline="") as stream:
        write(stream, records)


def show(records, cases):
    print("Время и максимальный RSS процесса")
    for record in records:
        print(
            f"{record['file']:<23} {record['seconds']} с  {record['max_rss_kib']} КиБ"
        )
    print(
        "В каждой паре приведены модель и SimC. Прочерк означает отсутствие независимого счётчика."
    )
    for (health, profile), r in cases.items():
        consumed = r.get("simc_sd_consumed_per_s")
        usage = "—" if consumed is None else f"{60*consumed:.3f}"
        print(
            f"{health}% {profile}  DPS {r['dps']:.1f}/{r['simc_dps']:.1f} ({r['error_pct']:+.4f}%)  "
            f"ярость за Execute {r['execute_cost']:.3f}/{r['simc_execute_cost']:.3f}  "
            f"SD/мин {60*r['sd_per_s']:.3f}/{60*r['simc_sd_per_s']:.3f}  "
            f"расход стаков/мин {60*r['sd_consumed_per_s']:.3f}/{usage}  "
            f"время SD {r['sd_uptime']:.2%}/{r['simc_sd_uptime']:.2%}  "
            f"время Executioner {r['executioner_uptime']:.2%}/{r['simc_executioner_fraction']:.2%}  "
            f"средние стаки {r['executioner_mean_stacks']:.3f}/{r['simc_executioner_mean_stacks']:.3f}"
        )
        if r["demise"]:
            print(
                f"Модель SD за минуту от RPPM {60*r['sd_rppm_per_s']:.3f}, "
                f"от Imminent Demise {60*r['demise_per_s']:.3f}"
            )
    errors = [abs(r["error_pct"]) for r in cases.values()]
    print(f"Средняя абсолютная ошибка {mean(errors):.5f}%, максимум {max(errors):.5f}%")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", nargs="?", type=Path)
    parser.add_argument("output", nargs="?", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", type=Path, metavar="FOLDER")
    mode.add_argument("--reference", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--demise", action="store_true")
    parser.add_argument("--simc", type=Path)
    args = parser.parse_args()
    if (args.check or args.reference) and (args.binary or args.output):
        parser.error("folder mode cannot include positional arguments")
    if args.check and args.simc:
        parser.error("--check does not run SimC")
    if not (args.check or args.reference) and not (args.output and args.binary):
        parser.error("supply BINARY NEW_FOLDER or --check FOLDER")
    try:
        if args.reference:
            write(
                sys.stdout,
                list(
                    compare(
                        args.reference, (args.simc or base.SIMC).resolve(), args.demise
                    )
                ),
            )
        else:
            folder = (args.check or args.output).resolve()
            if not args.check:
                run(
                    args.binary.resolve(),
                    folder,
                    (args.simc or base.SIMC).resolve(),
                    args.demise,
                )
            show(*audit(folder, args.demise))
    except (ValueError, OSError, csv.Error) as error:
        parser.error(str(error))
