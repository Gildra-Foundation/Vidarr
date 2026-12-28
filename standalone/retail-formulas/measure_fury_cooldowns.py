"""Measure eight Fury cooldown controls in each fixed target phase.

Use BINARY NEW_FOLDER [--simc PATH] to freeze both predictions before
independent verification. Use --check FOLDER to audit a bundle offline.
"""

import argparse
import csv
from dataclasses import dataclass
from hashlib import sha256
from math import fsum, isclose
from pathlib import Path
from statistics import mean
import sys
from types import ModuleType
from typing import Callable

from check_rotation_report import (
    COMPONENTS,
    HERO_ONLY,
    check_rage,
    number,
    require,
    rows,
    schema,
)
from measure_fury_rotation import measure
from measure_fury_slayer import write
from measure_fury_sudden import MANIFEST, manifest
import verify_fury_rotation as base
import verify_fury_cooldowns as cd

SOURCES = {**COMPONENTS, "execute": ("execute",)}
CLOCKS = {f"{name}_{unit}" for name in cd.BUTTONS for unit in ("per_s", "uptime")}
EXTRA = CLOCKS | cd.BUTTONS.keys() | {"overlap"}
METRICS = (
    {k for k in schema(True, False, SOURCES) if k.startswith("simc_")}
    | {f"simc_{k}" for k in CLOCKS}
    | {"simc_overlap_lower", "simc_overlap_upper", "simc_spent", "simc_execute_spend"}
)


@dataclass(frozen=True)
class Series:
    name: str
    script: str
    adapter: ModuleType
    extra: frozenset[str] = frozenset()
    metrics: frozenset[str] = frozenset()
    additional_damage: Callable | None = None
    check_predictions: Callable | None = None

    flags = tuple(cd.BUTTONS)
    choices = {}
    resource_check = None
    heroes = False

    def execute_available(self, health):
        return health == 15

    @property
    def arguments(self):
        return (f"--{self.name}",)

    def prediction_fields(self, health):
        return (
            schema(
                False, False, SOURCES if self.execute_available(health) else COMPONENTS
            )
            | EXTRA
            | self.extra
        )

    def observed_fields(self):
        return METRICS | self.metrics

    def check(self, data, branch, control, label, reference=False):
        validate(data, branch, control, label, reference, self)

    @property
    def files(self):
        return {health: f"{self.name}-{health}.csv" for health in cd.HEALTH}

    @property
    def reference(self):
        return f"{self.name}-reference.csv"


STANDARD = Series("cooldowns", __file__, cd)
FILES, REFERENCE = STANDARD.files, STANDARD.reference


def validate_clocks(data, control, label, reference):
    prefix = "simc_" if reference else ""
    for name, (_, _, duration) in cd.BUTTONS.items():
        duration = getattr(control, "durations", {}).get(name, duration)
        rate = data[f"{prefix}{name}_per_s"]
        fraction = data[f"{prefix}{name}_uptime"]
        if name not in control.actions:
            require(rate == fraction == 0, f"{label} unexpected {name}")
            continue
        limit = 1 / 90
        if name == "recklessness" and hasattr(control, "anger_divisor"):
            limit += data[prefix + "spent"] / control.anger_divisor / 90
            if reference:
                limit += 1 / cd.SECONDS
        require(
            0 < rate <= limit + 5.1e-9 and 0 < fraction <= 1,
            f"{label} {name} cooldown or uptime",
        )
        # The stationary rate has no encounter boundary. SimC can clip
        # at most the last activation. Allow for CSV rounding to 8 places.
        missing = duration * rate - fraction
        cap = duration / cd.SECONDS if reference else 0
        require(-1.1e-7 <= missing <= cap + 1.1e-7, f"{label} {name} duration")
    x, y = (data[f"{prefix}{name}_uptime"] for name in cd.BUTTONS)
    if reference:
        lo, hi = data["simc_overlap_lower"], data["simc_overlap_upper"]
    else:
        lo = hi = data["overlap"]
    require(
        max(0, x + y - 1) - 1e-8 <= lo <= hi + 1e-12 and hi <= min(x, y) + 1e-8,
        f"{label} overlap",
    )
    if len(control.actions) == 1:
        require(lo == hi == 0, f"{label} single cooldown overlap")
    else:
        # Both zero-GCD actions lead the same list and have the same
        # recharge. The reference overlap is bounded, not assumed exact.
        require(
            hi > 0
            and isclose(
                data[prefix + "recklessness_per_s"],
                data[prefix + "avatar_per_s"],
                abs_tol=1e-8,
            ),
            f"{label} joint activations",
        )


def validate(data, branch, control, label, reference=False, series=STANDARD):
    prefix = "simc_" if reference else ""
    require(
        all(v >= 0 for v in data.values()) and data[prefix + "dps"] > 0,
        f"{label} negative metric or zero DPS",
    )
    validate_clocks(data, control, label, reference)
    components = []
    if series.additional_damage:
        components.append(series.additional_damage(data, control, label, reference))
    for key, names in SOURCES.items():
        active = (
            key not in HERO_ONLY
            and (key != "ww" or branch == "slayer")
            and (key != "execute" or series.execute_available(control.health))
        )
        if reference and key in HERO_ONLY:
            continue
        for name in names if reference else (key,):
            damage = data[f"{prefix}{name}_dps"]
            components.append(damage)
            require((damage > 0) == active, f"{label} {name} damage")
            if name != "auto":
                rate = data[f"{prefix}{name}_per_s"]
                require((rate > 0) == active, f"{label} {name} frequency")
    require(
        abs(fsum(components) - data[prefix + "dps"])
        <= (1e-7 if reference else 5.01e-6),
        f"{label} total damage",
    )
    if series.resource_check is not None:
        series.resource_check(data, control, label, reference)
    elif reference:
        cost = data["simc_execute_spend"]
        casts = data["simc_execute_per_s"]
        require(
            data["simc_enrage_fraction"] <= 1
            and 20 * casts - 1e-8 <= cost <= 40 * casts + 1e-8
            and isclose(data["simc_spent"], 80 * data["simc_rampage_per_s"] + cost),
            f"{label} reference rage or Enrage",
        )
    else:
        require(
            data["residual"] <= 1e-10 and max(data["idle"], data["enrage"]) <= 1,
            f"{label} state bounds",
        )
        check_rage(data, label)


def predictions(folder, series=STANDARD):
    frozen = {}
    for health, filename in series.files.items():
        data = (folder / filename).read_bytes()
        digest = sha256(data).hexdigest()
        fields = series.prediction_fields(health)
        for row in rows(data, filename, fields):
            if health == 100 and not series.execute_available(health):
                # The ordinary Rust header omits Execute. The joint report
                # always has these columns, explicitly zero outside Execute.
                row.update(
                    execute_phase="0",
                    execute_dps="0",
                    execute_per_s="0",
                    execute_spend="0",
                )
            base.check(
                row,
                grid="Five",
                heroes=str(int(series.heroes)),
                execute_phase=str(int(health == 15)),
            )
            profile, branch = row["profile"], row["branch"]
            require(
                all(row[k] in series.choices.get(k, ("0", "1")) for k in series.flags),
                "invalid control flags",
            )
            flags = tuple(int(row[k]) for k in series.flags)
            control = series.adapter.Control(health, *flags)
            key = health, profile, branch, *flags
            label = str(key)
            require(
                profile in base.PROFILES and key not in frozen, f"{label} invalid case"
            )
            control.validate(branch, series.heroes, series.execute_available(health))
            require(0 < int(row["states"]) <= int(row["links"]), f"{label} graph")
            values = {
                k: number(v, label)
                for k, v in row.items()
                if k not in ("profile", "branch", "grid")
            }
            series.check(values, branch, control, label)
            frozen[key] = dict(row, health_pct=health, prediction_sha256=digest)
    require(
        len(frozen)
        == len(series.files) * len(base.PROFILES) * len(series.adapter.MODES),
        "incomplete predictions",
    )
    if series.check_predictions:
        series.check_predictions(frozen)
    return frozen


def compare(folder, simc, series=STANDARD):
    frozen = predictions(folder, series)
    base.verify_binary(simc)
    # Require every requested action list before the first external measurement.
    requests = []
    for (health, profile, branch, *flags), row in frozen.items():
        control = series.adapter.Control(health, *flags)
        text = series.adapter.actor(profile, branch, control)
        requests.append((row, profile, branch, control, text))
    for row, profile, branch, control, text in requests:
        report = base.native(simc, text, cd.ITERATIONS, cd.SECONDS)
        observed = series.adapter.reference(report, profile, branch, control)
        yield dict(
            **row,
            **observed,
            actor_sha256=sha256(text.encode()).hexdigest(),
            n=cd.ITERATIONS,
            seconds=cd.SECONDS,
            seed=base.SEED,
            error_pct=100 * (float(row["dps"]) / observed["simc_dps"] - 1),
        )


def audit(folder, series=STANDARD):
    records = manifest(
        folder, [folder / f for f in series.files.values()], series.reference
    )
    frozen = predictions(folder, series)
    metrics = series.observed_fields()
    fields = (
        set(next(iter(frozen.values())))
        | metrics
        | {"actor_sha256", "n", "seconds", "seed", "error_pct"}
    )
    cases = {}
    for row in rows((folder / series.reference).read_bytes(), series.reference, fields):
        profile, branch = row["profile"], row["branch"]
        health, *flags = (int(row[k]) for k in ("health_pct", *series.flags))
        key = health, profile, branch, *flags
        label = str(key)
        require(key in frozen and key not in cases, f"{label} invalid reference")
        require(
            all(row[k] == str(v) for k, v in frozen[key].items()),
            f"{label} frozen prediction mismatch",
        )
        control = series.adapter.Control(health, *flags)
        text = series.adapter.actor(profile, branch, control)
        base.check(
            row,
            n=str(cd.ITERATIONS),
            seconds=str(cd.SECONDS),
            seed=str(base.SEED),
            actor_sha256=sha256(text.encode()).hexdigest(),
        )
        observed = {k: number(row[k], label) for k in metrics}
        series.check(observed, branch, control, label, True)
        error = 100 * (float(row["dps"]) / observed["simc_dps"] - 1)
        require(
            abs(number(row["error_pct"], label) - error) <= 1e-10,
            f"{label} signed error",
        )
        cases[key] = dict(
            **observed,
            error_pct=error,
            **{
                k: float(v)
                for k, v in frozen[key].items()
                if k not in ("profile", "branch", "grid", "prediction_sha256")
            },
        )
    require(cases.keys() == frozen.keys(), "missing references")
    return records, cases


def run(binary, folder, simc, series=STANDARD):
    if not sys.platform.startswith("linux"):
        raise RuntimeError("RSS units require Linux")
    folder.mkdir(parents=True, exist_ok=False)
    records = []
    for health, filename in series.files.items():
        phase = ["--execute"] if health == 15 else []
        records.append(
            measure([binary, "5", *series.arguments, *phase], folder / filename)
        )
    predictions(folder, series)
    command = [
        sys.executable,
        "-B",
        Path(series.script).resolve(),
        "--reference",
        folder,
        "--simc",
        simc,
    ]
    records.append(measure(command, folder / series.reference))
    with (folder / MANIFEST).open("x", newline="") as stream:
        write(stream, records)


def show(records, cases):
    for record in records:
        print(f"{record['file']}  {record['seconds']} с  {record['max_rss_kib']} КиБ")
    print(
        f"Стационарная модель / SimC за {cd.SECONDS} с. Границы перекрытия в SimC рассчитаны по секундам."
    )
    for (health, profile, branch, reck, avatar), r in cases.items():
        names = cd.Control(health, reck, avatar).actions
        print(
            f"{health}% {profile} {branch}  DPS {r['dps']:.1f}/{r['simc_dps']:.1f} ({r['error_pct']:+.4f}%)",
            end="",
        )
        for name in names:
            print(
                f"  {name}/мин {60*r[name+'_per_s']:.4f}/{60*r['simc_'+name+'_per_s']:.4f}"
                f"  время {r[name+'_uptime']:.3%}/{r['simc_'+name+'_uptime']:.3%}",
                end="",
            )
        if len(names) == 2:
            print(
                f"  вместе {r['overlap']:.3%}/[{r['simc_overlap_lower']:.3%}, {r['simc_overlap_upper']:.3%}]",
                end="",
            )
        print()
    errors = [abs(r["error_pct"]) for r in cases.values()]
    print(f"Средняя абсолютная ошибка {mean(errors):.5f}%, максимум {max(errors):.5f}%")


def main(series, description, display):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("binary", nargs="?", type=Path)
    parser.add_argument("output", nargs="?", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", type=Path, metavar="FOLDER")
    mode.add_argument("--reference", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--simc", type=Path)
    args = parser.parse_args()
    if args.check or args.reference:
        if args.binary or args.output:
            parser.error("folder mode cannot include positional arguments")
    elif not (args.output and args.binary):
        parser.error("supply BINARY NEW_FOLDER or --check FOLDER")
    if args.check and args.simc:
        parser.error("--check does not run SimC")
    try:
        if args.reference:
            write(
                sys.stdout,
                list(
                    compare(args.reference, (args.simc or base.SIMC).resolve(), series)
                ),
            )
        else:
            folder = (args.check or args.output).resolve()
            if not args.check:
                run(
                    args.binary.resolve(),
                    folder,
                    (args.simc or base.SIMC).resolve(),
                    series,
                )
            display(*audit(folder, series))
    except (ValueError, OSError, csv.Error) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main(STANDARD, __doc__, show)
