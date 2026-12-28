"""Sensitivity of the Fury cooldown controls to rage projection.

No external simulator calls. Predictions are measured in separate processes
before reading the existing independent cooldown report.
"""

import argparse
from pathlib import Path
from statistics import mean
import sys
import measure_fury_cooldowns as controls
import verify_fury_cooldowns as cd
from check_rotation_report import number, require, rows

# name, CLI grid, CSV grid, target health, restrict to Slayer
RUNS = (
    ("slayer-5.csv", "5", "Five", 15, True),
    ("slayer-1.csv", "1", "One", 15, True),
    ("slayer-thresholds.csv", "thresholds", "Thresholds", 15, True),
    ("thresholds-100.csv", "thresholds", "Thresholds", 100, False),
    ("thresholds-15.csv", "thresholds", "Thresholds", 15, False),
)


def run(binary, folder):
    require(sys.platform.startswith("linux"), "RSS units require Linux")
    folder.mkdir(parents=True, exist_ok=False)
    times = []
    for name, grid, _, health, slayer in RUNS:
        command = [binary, grid]
        if slayer:
            command.append("--slayer-only")
        command.extend(["--cooldowns", "--bins=2"])
        if health == 15:
            command.append("--execute")
        times.append(controls.measure(command, folder / name))
    with (folder / controls.MANIFEST).open("x", newline="") as out:
        controls.write(out, times)


def audit(folder, reference):
    _, external = controls.audit(reference)
    paths = [folder / r[0] for r in RUNS]
    times = controls.manifest(folder, paths[:-1], paths[-1].name)
    duplicates = {}
    for (name, _, grid, health, slayer), timing in zip(RUNS, times, strict=True):
        expected = {
            k for k in external if k[0] == health and (not slayer or k[2] == "slayer")
        }
        fields = (
            controls.schema(
                False, False, controls.SOURCES if health == 15 else controls.COMPONENTS
            )
            | controls.EXTRA
            | {"weapon_bins"}
        )
        cases = {}
        for row in rows((folder / name).read_bytes(), name, fields):
            controls.base.check(row, grid=grid, heroes="0", weapon_bins="2")
            if health == 15:
                controls.base.check(row, execute_phase="1")
            else:
                row.update(execute_spend="0", execute_per_s="0", execute_dps="0")
            require(all(row[k] in ("0", "1") for k in cd.BUTTONS), name)
            branch = row["branch"]
            reck, avatar = (int(row[k]) for k in cd.BUTTONS)
            key = health, row["profile"], branch, reck, avatar
            require(key in expected and key not in cases, f"{name} unexpected case")
            control = cd.Control(health, reck, avatar)
            stats = {
                k: number(v, name)
                for k, v in row.items()
                if k not in ("profile", "branch", "grid")
            }
            require(0 < int(row["states"]) <= int(row["links"]), name)
            controls.validate(stats, branch, control, name)
            if slayer and grid == "Thresholds":
                duplicates[key] = row
            elif grid == "Thresholds" and key in duplicates:
                require(
                    row == duplicates[key], f"{name} isolated Slayer prediction changed"
                )
            ref = external[key]
            cases[key] = (
                100 * (stats["dps"] / ref["simc_dps"] - 1),
                1000 * (stats["rampage_per_s"] - ref["simc_rampage_per_s"]),
            )
        require(cases.keys() == expected, f"{name} incomplete cases")
        yield timing, cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path, help="frozen cooldown report")
    parser.add_argument("folder", type=Path, help="sensitivity measurements")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--binary", type=Path)
    args = parser.parse_args()
    if args.binary:
        run(args.binary.resolve(), args.folder)
    for timing, cases in audit(args.folder, args.reference):
        print(timing["file"], timing["seconds"], "s", timing["max_rss_kib"], "KiB")
        for key, (e, d) in cases.items():
            print(*key, f"{e:+.4f}% {d:+.4f}")
        errors, deltas = zip(*cases.values())
        print(
            f"MAE {mean(map(abs,errors)):.5f}% max {max(map(abs,errors)):.5f}% Rampage/1000s {mean(map(abs,deltas)):.5f}"
        )


if __name__ == "__main__":
    main()
