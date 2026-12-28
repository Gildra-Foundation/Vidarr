"""Measure the Sudden Death grids, or audit a saved bundle without running SimC.

Use BINARY NEW_FOLDER to collect predictions before one shared external
reference. Use --check FOLDER to verify checksums and recompute errors.
Pass --coarse-only on both commands for a five-point-only bundle.
"""

import argparse
import csv
from hashlib import sha256
from math import fsum, isclose
from pathlib import Path
from statistics import mean
import sys

from check_rotation_report import number, require, rows
from measure_fury_rotation import measure
from verify_fury_rotation import ATTACKS, CASES, HANDS, SEED, SIMC
import verify_fury_sudden as sudden

REFERENCE = "sudden-reference.csv"
MANIFEST = "measurements.csv"
ACTIONS = (*HANDS, *ATTACKS, "execute")
OBSERVED = {
    "simc_dps",
    "simc_se",
    "simc_enrage_fraction",
    "simc_sd_per_s",
    "simc_sd_refresh_per_s",
    "simc_sd_consumed_per_s",
    "simc_sd_uptime",
    "simc_spent",
    "simc_execute_spend",
    "simc_execute_cost",
    "simc_execute_cost_with_warmup",
} | {f"simc_{key}_{unit}" for key in ACTIONS for unit in ("dps", "per_s")}


def grids(coarse_only):
    return {"Five": "5"} if coarse_only else {"Five": "5", "One": "1"}


def run(binary, folder, simc=SIMC, coarse_only=False):
    if not sys.platform.startswith("linux"):
        raise RuntimeError("RSS units require Linux")
    folder.mkdir(parents=True, exist_ok=False)
    measurements, paths = [], []
    for grid, step in grids(coarse_only).items():
        path = folder / f"sudden-{step}.csv"
        measurements.append(measure([binary, step, "--sudden"], path))
        require(grid in sudden.predictions([path]), f"{path.name} wrong grid")
        paths.append(path)
    verifier = Path(sudden.__file__).resolve()
    command = [sys.executable, "-B", verifier, "--simc", simc, *paths]
    measurements.append(measure(command, folder / REFERENCE))
    with (folder / MANIFEST).open("x", newline="") as out:
        writer = csv.DictWriter(
            out, fieldnames=measurements[0].keys(), lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(measurements)


def manifest(folder, paths, reference=REFERENCE):
    names = [*(p.name for p in paths), reference]
    columns = {"file", "seconds", "max_rss_kib", "sha256"}
    records = list(rows((folder / MANIFEST).read_bytes(), MANIFEST, columns))
    require(
        [r["file"] for r in records] == names,
        "unexpected measurements or process order",
    )
    require(
        {p.name for p in folder.glob("*.csv")} == {*names, MANIFEST},
        "unexpected CSV files",
    )
    for record in records:
        name = record["file"]
        require(
            number(record["seconds"], name) > 0 and int(record["max_rss_kib"]) > 0,
            f"{name} time or RSS",
        )
        require(
            sha256((folder / name).read_bytes()).hexdigest() == record["sha256"],
            f"{name} SHA256 mismatch",
        )
    return records


def verify_observed(row, pair):
    label = "/".join(pair)
    obs = {k: number(row[k], label) for k in OBSERVED}
    require(all(v >= 0 for v in obs.values()), f"{label} negative metric")
    require(
        obs["simc_dps"] > 0
        and obs["simc_enrage_fraction"] <= 1
        and isclose(
            fsum(obs[f"simc_{name}_dps"] for name in ACTIONS),
            obs["simc_dps"],
            abs_tol=1e-7,
        ),
        f"{label} reference damage",
    )
    for action in ACTIONS:
        active = action != "whirlwind" or pair[1] == "slayer"
        require(
            (obs[f"simc_{action}_per_s"] > 0) == active
            and (obs[f"simc_{action}_dps"] > 0) == active,
            f"{label} unexpected {action} activity",
        )
    casts = obs["simc_execute_per_s"]
    require(
        0 < obs["simc_sd_uptime"] <= 1
        and 0 < casts == obs["simc_sd_consumed_per_s"] <= obs["simc_sd_per_s"] + 1e-10
        and obs["simc_sd_refresh_per_s"] < obs["simc_sd_per_s"],
        f"{label} Sudden Death rates",
    )
    spent = obs["simc_execute_spend"]
    require(
        isclose(spent, casts * obs["simc_execute_cost"], abs_tol=1e-9)
        and isclose(
            obs["simc_spent"], spent + 80 * obs["simc_rampage_per_s"], abs_tol=1e-9
        )
        and max(obs["simc_execute_cost"], obs["simc_execute_cost_with_warmup"])
        <= 40 + 1e-7,
        f"{label} Execute rage",
    )
    return obs


def audit(folder, coarse_only=False):
    files = [folder / f"sudden-{step}.csv" for step in grids(coarse_only).values()]
    records = manifest(folder, files)
    frozen = sudden.predictions(files)
    require(list(frozen) == list(grids(coarse_only)), "mismatched grids")
    fields = (
        set(frozen["Five"][CASES[0]])
        | OBSERVED
        | {"error_pct", "n", "seconds", "seed", "actor_sha256"}
    )
    cases = {grid: {} for grid in frozen}
    observed = {}
    for row in rows((folder / REFERENCE).read_bytes(), REFERENCE, fields):
        pair = row["profile"], row["branch"]
        grid = row["grid"]
        require(
            grid in frozen and pair in CASES and pair not in cases[grid],
            "invalid reference pair",
        )
        label = f"{grid} {'/'.join(pair)}"
        require(
            all(row[k] == str(v) for k, v in frozen[grid][pair].items()),
            f"{label} frozen prediction mismatch",
        )
        require(
            (row["n"], row["seconds"], row["seed"]) == ("300", "1200", str(SEED))
            and row["actor_sha256"] == sha256(sudden.actor(*pair).encode()).hexdigest(),
            f"{label} reference settings",
        )
        obs = verify_observed(row, pair)
        require(
            observed.setdefault(pair, obs) == obs,
            f"{label} mismatched shared reference",
        )
        error = 100 * (float(row["dps"]) / obs["simc_dps"] - 1)
        require(
            abs(number(row["error_pct"], label) - error) <= 1e-10,
            f"{label} signed error",
        )
        cases[grid][pair] = {
            k: float(row[k])
            for k in (
                "dps",
                "execute_cost",
                "execute_spend",
                "spent",
                "sd_per_s",
                "sd_uptime",
                "sd_consumed_per_s",
            )
        }
        cases[grid][pair].update(obs, error_pct=error)
    require(
        all(group.keys() == set(CASES) for group in cases.values()),
        "missing reference pair",
    )
    return records, cases


def show(records, cases):
    print("Время и пиковый RSS процесса для четырёх профилей")
    for record in records:
        print(
            f"{record['file']:<23} {record['seconds']} с  {record['max_rss_kib']} КиБ"
        )
    print("В парах значений сначала указана модель, затем SimC. Разогрев исключён.")
    for grid, group in cases.items():
        print(f"Шаг {grids(False)[grid]}")
        for pair in CASES:
            r = group[pair]
            print(
                f"{'/'.join(pair):<12} DPS {r['dps']:.1f}/{r['simc_dps']:.1f} ({r['error_pct']:+.4f}%)  "
                f"ярость за Execute {r['execute_cost']:.3f}/{r['simc_execute_cost']:.3f}  "
                f"на Execute за с {r['execute_spend']:.4f}/{r['simc_execute_spend']:.4f}  "
                f"общий расход за с {r['spent']:.4f}/{r['simc_spent']:.4f}  "
                f"SD/мин {60*r['sd_per_s']:.3f}/{60*r['simc_sd_per_s']:.3f}  "
                f"расход стаков/мин {60*r['sd_consumed_per_s']:.3f}/{60*r['simc_sd_consumed_per_s']:.3f}  "
                f"время SD {r['sd_uptime']:.2%}/{r['simc_sd_uptime']:.2%}"
            )
        errors = [abs(r["error_pct"]) for r in group.values()]
        print(
            f"Средняя абсолютная ошибка {mean(errors):.5f}%, максимум {max(errors):.5f}%"
        )
    if "One" in cases:
        diff = {
            "/".join(pair): cases["Five"][pair]["dps"] / cases["One"][pair]["dps"] - 1
            for pair in CASES
        }
        print("DPS шага 5 относительно шага 1")
        print(*(f"{name} {value:+.5%}" for name, value in diff.items()))
        print(
            f"Средний модуль расхождения {mean(map(abs,diff.values())):.5%}, максимум {max(map(abs,diff.values())):.5%}"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", nargs="?", type=Path)
    parser.add_argument("output", nargs="?", type=Path)
    parser.add_argument("--check", type=Path, metavar="FOLDER")
    parser.add_argument("--coarse-only", action="store_true")
    parser.add_argument("--simc", type=Path)
    args = parser.parse_args()
    if args.check and any((args.binary, args.output, args.simc)):
        parser.error("--check accepts only a folder and optional --coarse-only")
    if not args.check and not (args.binary and args.output):
        parser.error("supply BINARY NEW_FOLDER or --check FOLDER")
    try:
        folder = (args.check or args.output).resolve()
        if not args.check:
            run(
                args.binary.resolve(),
                folder,
                (args.simc or SIMC).resolve(),
                args.coarse_only,
            )
        show(*audit(folder, args.coarse_only))
    except (ValueError, OSError, csv.Error) as error:
        parser.error(str(error))
