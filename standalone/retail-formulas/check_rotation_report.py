"""Audit a frozen Fury validation bundle without running a model or SimC.

The manifest records process order. File digests check consistency with that
manifest, not an external timestamp or a signature of the manifest itself.
All comparisons use only matching (profile, branch) pairs. Pass the directory
of an Execute run to compare its two grids at fixed 15% health.
"""

import argparse
import csv
from hashlib import sha256
import io
import json
from math import fsum, isfinite
from pathlib import Path
from statistics import mean

from verify_fury_rotation import CASES, SEED, actor

GRIDS = {
    "base-exact.csv": "Exact",
    "base-5.csv": "Five",
    "base-2.csv": "Two",
    "base-1.csv": "One",
    "heroes-5.csv": "Five",
    "execute-5.csv": "Five",
    "execute-1.csv": "One",
    "heroes-execute-5.csv": "Five",
    "heroes-execute-1.csv": "One",
}
REFERENCES = {
    "base-reference.csv": "base-1.csv",
    "heroes-reference.csv": "heroes-5.csv",
    "execute-reference.csv": "execute-1.csv",
    "heroes-execute-reference.csv": "heroes-execute-1.csv",
}
COMPONENTS = {
    "auto": ("auto_attack_mh", "auto_attack_oh"),
    "bt": ("bloodthirst",),
    "rb": ("raging_blow",),
    "rampage": ("rampage",),
    "ww": ("whirlwind",),
    "tc": ("thunder_clap",),
    "lightning": ("lightning_strike_raging_blow", "lightning_strike_thunder_clap"),
    "slayer": ("slayers_strike",),
}
HERO_ONLY = {"tc", "lightning", "slayer"}
EXECUTIONER = ("uptime", "mean_stacks", "at_execute", "bonus_dps", "overflow_bound")
DEFAULT = Path(__file__).resolve().parents[2] / "docs/gildra-engine/fury-rotation"


def require(condition, label):
    if not condition:
        raise ValueError(label)


def rows(data, label, columns):
    reader = csv.reader(io.StringIO(data.decode("utf-8")), strict=True)
    header = next(reader, [])
    require(set(header) == columns and len(header) == len(columns), f"{label} columns")
    for line, values in enumerate(reader, 2):
        require(len(values) == len(header), f"{label} row {line}")
        yield dict(zip(header, values))


def number(text, label):
    value = float(text)
    require(isfinite(value), f"{label} non-finite value")
    return value


def series(filename):
    # Base and heroes are one bundle. Each Execute variant is measured
    # independently, with both grid sizes complete before verification.
    return filename.rsplit("-", 1)[0] if "execute-" in filename else "standard"


def manifest(folder):
    columns = {"file", "seconds", "max_rss_kib", "sha256"}
    measurements = {}
    data = (folder / "measurements.csv").read_bytes()
    entries = list(rows(data, "measurements", columns))
    require(entries, "empty measurements")
    group = series(entries[0]["file"])
    files = {f for f in (*GRIDS, *REFERENCES) if series(f) == group}
    predictions = files & GRIDS.keys()
    for row in entries:
        name = row["file"]
        require(name in files and name not in measurements, f"invalid file {name}")
        require(
            name in predictions or predictions <= measurements.keys(),
            "reference before predictions",
        )
        seconds = number(row["seconds"], name)
        rss = int(row["max_rss_kib"])
        require(seconds > 0 and rss > 0, f"{name} time or RSS")
        measurements[name] = dict(
            seconds=seconds, max_rss_kib=rss, sha256=row["sha256"]
        )
    require(measurements.keys() == files, "incomplete measurements")
    return measurements


def schema(reference, heroes, sources):
    keys = {"profile", "branch", "dps"}
    if "execute" in sources:
        keys.add("execute_phase")
        if not reference:
            keys.add("execute_spend")
        if heroes:
            if reference:
                keys.add("simc_executioner_mean_stacks")
            else:
                keys.update(f"executioner_{k}" for k in EXECUTIONER)
    if not reference:
        keys.update(
            "heroes grid states links residual enrage idle generated refunded spent wasted".split()
        )
        keys.update(f"{name}_dps" for name in sources)
        keys.update(f"{name}_per_s" for name in sources if name != "auto")
    else:
        keys.update(
            "simc_dps error_pct simc_se simc_enrage_fraction n seconds seed actor_sha256".split()
        )
        if heroes:
            keys.update(("simc_executioner_fraction", "heroes"))
        for key, names in sources.items():
            if heroes or key not in HERO_ONLY:
                keys.update(
                    f"simc_{name}_{unit}" for name in names for unit in ("dps", "per_s")
                )
    return keys


def check_rage(r, label):
    # Each rate or amount rounds to 8 places. Compare in rage/second
    # to avoid magnifying rounding errors at low cast rates.
    balance = r["generated"] + r["refunded"] - r["spent"] - r["wasted"]
    require(abs(balance) <= 2.01e-8, f"{label} rage balance")
    spend = r.get("execute_spend", 0.0)
    if "execute_per_s" in r:
        rate = r["execute_per_s"]
        require(
            20 * rate - 1.06e-7 <= spend <= 40 * rate + 2.06e-7,
            f"{label} execute cost",
        )
    # Crashing Thunder makes Thunder Clap free. Only Rampage can
    # proc Frothing Berserker (20% chance to refund 10%).
    rampage = r["spent"] - spend
    require(
        abs(rampage - 80 * r["rampage_per_s"]) <= 4.11e-7,
        f"{label} rage spend",
    )
    require(abs(r["refunded"] - 0.02 * rampage) <= 5.3e-9, f"{label} rage refund")


def executioner(r, label, reference, slayer):
    if reference:
        values = dict(
            uptime=r["simc_executioner_fraction"],
            mean_stacks=r["simc_executioner_mean_stacks"],
        )
    else:
        values = {k: r[f"executioner_{k}"] for k in EXECUTIONER}
    if not slayer:
        require(not any(values.values()), f"{label} Executioner on Thane")
        return values
    uptime = values["uptime"]
    require(
        0 < uptime <= 1
        and uptime - 1e-8 <= values["mean_stacks"] <= 5 * uptime + 3.01e-8,
        f"{label} Executioner stacks",
    )
    if not reference:
        # The bonus is already in execute_dps. The overflow bound is on
        # probability per decision, never an error bound on predicted DPS.
        require(
            0 < values["at_execute"] <= 5
            and 0 < values["bonus_dps"] < r["execute_dps"]
            and values["overflow_bound"] <= 1,
            f"{label} Executioner prediction",
        )
    return values


def cases(name, data, weapon_bins=1, *, actor_factory=actor, expected_grid=None):
    heroes = name.startswith("heroes-")
    execute = "execute-" in name
    sources = {**COMPONENTS, "execute": ("execute",)} if execute else COMPONENTS
    if heroes and execute:
        sources["lightning"] += ("lightning_strike_execute",)
    reference = name in REFERENCES
    found = {}
    columns = schema(reference, heroes, sources)
    if weapon_bins != 1:
        columns.add("weapon_bins")
    for row in rows(data, name, columns):
        require(
            row.pop("weapon_bins", "1") == str(weapon_bins),
            f"{name} inconsistent weapon bin count",
        )
        pair = row.pop("profile"), row.pop("branch")
        label = f"{name} {'/'.join(pair)}"
        require(pair in CASES and pair not in found, f"{label} invalid pair")
        require(row.pop("heroes", "0") == str(int(heroes)), f"{label} hero mode")
        if execute:
            require(row.pop("execute_phase") == "1", f"{label} execute phase")
        if reference:
            digest = sha256(actor_factory(*pair, heroes, execute).encode()).hexdigest()
            require(row.pop("actor_sha256") == digest, f"{label} actor hash")
            require(
                (row["n"], row["seconds"], row["seed"]) == ("300", "1200", str(SEED)),
                f"{label} control settings",
            )
        else:
            require(row.pop("grid") == (expected_grid or GRIDS[name]), f"{label} grid")
            require(0 < int(row["states"]) <= int(row["links"]), f"{label} chain size")
        r = {key: number(value, label) for key, value in row.items()}
        require(
            r["dps"] > 0 and all(v >= 0 for k, v in r.items() if k != "error_pct"),
            f"{label} negative metric",
        )
        if reference:
            require(
                r["simc_dps"] > 0
                and r["simc_enrage_fraction"] <= 1
                and r.get("simc_executioner_fraction", 0) <= 1,
                f"{label} reference bounds",
            )
            components = {
                k: fsum(r.get(f"simc_{n}_dps", 0) for n in names)
                for k, names in sources.items()
            }
            require(
                abs(fsum(components.values()) - r["simc_dps"]) <= 1e-7,
                f"{label} reference damage",
            )
            error = 100 * (r["dps"] / r["simc_dps"] - 1)
            require(abs(error - r["error_pct"]) <= 1e-10, f"{label} signed error")
        else:
            require(
                r["enrage"] <= 1 and r["idle"] <= 1 and r["residual"] <= 1e-10,
                f"{label} state bounds",
            )
            components = {k: r[f"{k}_dps"] for k in sources}
            # Each damage component and the total round to 6 places.
            damage_tol = (len(components) + 1) * 5e-7 + 1e-8
            require(
                abs(fsum(components.values()) - r["dps"]) <= damage_tol,
                f"{label} predicted damage",
            )
            check_rage(r, label)
        for key, value in components.items():
            active = {
                "ww": pair[1] == "slayer",
                "tc": heroes and pair[1] == "thane",
                "lightning": heroes and pair[1] == "thane",
                "slayer": heroes and pair[1] == "slayer",
            }.get(key, True)
            require((value > 0) == active, f"{label} {key} damage scope")
            if reference:
                for ability in sources[key]:
                    if active or f"simc_{ability}_per_s" in r:
                        require(
                            (r[f"simc_{ability}_per_s"] > 0) == active,
                            f"{label} {ability} rate",
                        )
            elif key != "auto":
                require((r[f"{key}_per_s"] > 0) == active, f"{label} {key} rate")
        found[pair] = dict(
            dps=r["dps"], total=r.get("simc_dps", r["dps"]), parts=components
        )
        if heroes and execute:
            found[pair]["executioner"] = executioner(
                r, label, reference, pair[1] == "slayer"
            )
            if reference and pair[1] == "thane":
                require(
                    r["simc_lightning_strike_execute_dps"] > 0
                    and r["simc_lightning_strike_execute_per_s"]
                    <= r["simc_execute_per_s"],
                    f"{label} Execute lightning",
                )
    require(found.keys() == set(CASES), f"{name} incomplete pairs")
    return found


def differences(predicted, baseline):
    result = {}
    for pair in CASES:
        left, right = predicted[pair], baseline[pair]
        delta = left["dps"] - right["total"]
        case = dict(
            dps=delta,
            pct=100 * delta / right["total"],
            components={k: left["parts"][k] - right["parts"][k] for k in left["parts"]},
        )
        if "executioner" in left and pair[1] == "slayer":
            model, control = left["executioner"], right["executioner"]
            case["executioner"] = dict(
                model=model,
                control=control,
                delta={k: model[k] - control[k] for k in control},
            )
        result["/".join(pair)] = case
    return result


def summarize(rows):
    errors = {key: abs(value["pct"]) for key, value in rows.items()}
    return dict(
        mae_pct=mean(errors.values()),
        peak_pct=max(errors.values()),
        worst=max(errors, key=errors.get),
        mae_dps=mean(abs(r["dps"]) for r in rows.values()),
    )


def audit(folder):
    measurements = manifest(folder)
    groups = {}
    for name, stats in measurements.items():
        data = (folder / name).read_bytes()
        require(sha256(data).hexdigest() == stats["sha256"], f"{name} SHA256 mismatch")
        groups[name] = cases(name, data)
    comparisons = {}
    combined = {}
    for ref, source in REFERENCES.items():
        if ref not in groups:
            continue
        for pair in CASES:
            require(
                groups[ref][pair]["dps"] == groups[source][pair]["dps"],
                f"{ref} does not match {source} {pair}",
            )
        delta = differences(groups[source], groups[ref])
        comparisons[source] = dict(
            reference=ref,
            **summarize(delta),
            cases=delta,
            time_ratio=measurements[ref]["seconds"] / measurements[source]["seconds"],
        )
        combined.update({f"{source}/{k}": v for k, v in delta.items()})
    report = dict(
        measurements=measurements, controls=comparisons, overall=summarize(combined)
    )
    group = series(next(iter(groups)))
    if group != "standard":
        key, baseline, names = "execute_vs_one", f"{group}-1.csv", (f"{group}-5.csv",)
    else:
        key, baseline = "base_vs_exact", "base-exact.csv"
        names = ("base-1.csv", "base-2.csv", "base-5.csv")
    report[key] = {}
    for name in names:
        delta = differences(groups[name], groups[baseline])
        report[key][name] = dict(**summarize(delta), cases=delta)
    return report


def show(report):
    print("Время и максимальный RSS процесса за четыре контроля")
    for name, row in report["measurements"].items():
        print(f"{name:<22} {row['seconds']:10.6f} с  {row['max_rss_kib']:8d} КиБ")
    print("Средняя и максимальная абсолютная ошибка, включая профиль с пиком")
    controls = report["controls"]
    total = len(CASES) * len(controls)
    for name, row in [*controls.items(), (f"Все {total}", report["overall"])]:
        print(
            f"{name:<22} {row['mae_pct']:.6f}%  {row['peak_pct']:.6f}%  {row['worst']}  MAE {row['mae_dps']:.3f} DPS"
        )
    print("Отношение времени внешней проверки к расчёту четырёх профилей")
    for name, row in report["controls"].items():
        print(f"{name:<22} {row['time_ratio']:.3f}×")
    print("Отклонения от SimC по источникам, DPS модели минус DPS SimC")
    execute = "execute_vs_one" in report
    columns = [*COMPONENTS, "execute"] if execute else COMPONENTS
    print(
        f"{'контроль':<27} {'ошибка':>11} {'всего':>9}",
        *(f"{k:>9}" for k in columns),
    )
    for name, row in report["controls"].items():
        for key, case in row["cases"].items():
            print(
                f"{name+' '+key:<27} {case['pct']:+10.6f}% {case['dps']:+9.3f}",
                *(f"{v:+9.3f}" for v in case["components"].values()),
            )
    if "heroes-execute-1.csv" in controls:
        print(
            "Executioner у Slayer. Для времени действия и среднего числа стаков указаны модель и SimC."
        )
        for key, case in controls["heroes-execute-1.csv"]["cases"].items():
            if "executioner" not in case:
                continue
            stacks = case["executioner"]
            m, c = stacks["model"], stacks["control"]
            print(
                f"{key}  время {m['uptime']:.3%} / {c['uptime']:.3%}  "
                f"стаки {m['mean_stacks']:.5f} / {c['mean_stacks']:.5f}  "
                f"модель при Execute {m['at_execute']:.5f}  вклад {m['bonus_dps']:.3f} DPS  "
                f"вероятность переполнения за решение ≤ {m['overflow_bound']:.4g}"
            )
    if execute:
        print("Execute, шаг 5 относительно 1, среднее и пиковое абсолютное расхождение")
        grids = report["execute_vs_one"]
    else:
        print(
            "Базовые сетки относительно exact, среднее и пиковое абсолютное расхождение"
        )
        grids = report["base_vs_exact"]
    for name, row in grids.items():
        print(
            f"{name:<22} {row['mae_pct']:.6f}%  {row['peak_pct']:.6f}%  {row['worst']}"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", nargs="?", type=Path, default=DEFAULT)
    parser.add_argument(
        "--json",
        action="store_true",
        help="Include per-component differences for each grid",
    )
    args = parser.parse_args()
    try:
        report = audit(args.folder)
    except (ValueError, OSError, csv.Error) as error:
        parser.error(str(error))
    if args.json:
        print(json.dumps(report, indent=2, allow_nan=False))
    else:
        show(report)
