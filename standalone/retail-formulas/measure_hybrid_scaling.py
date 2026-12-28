"""Measure fresh fury_hybrid processes for case 5 and all eight cases.

BINARY NEW_FOLDER [--repeats 3] [--batches 32] runs only the local binary.
--check DIR reads an existing bundle without launching any process.
"""

import argparse
import csv
from hashlib import sha256
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

ARCHIVE = (
    Path(__file__).resolve().parents[2]
    / "docs/gildra-engine/fury-rotation/hybrid/single/hybrid.csv"
)
EXTENDED = ARCHIVE.parents[1] / "extended/hybrid.csv"
WORKERS = (1, 2, 4, 8)
MODES = {"single.csv": ("--case=5",), "batch.csv": ()}
PARAMS = ("wall_s", "user_s", "sys_s", "max_rss_kib")
HEADER = ("file", "repeat", "repeats", "workers", "batches", *PARAMS, "sha256")
MANIFEST = "measurements.csv"
SEED, WARMUP, CYCLES = 908173, 4, 64


def schedule(repeats):
    # Interleave the modes and rotate the starting worker count.
    for i in range(repeats):
        for j in range(len(WORKERS)):
            for name in MODES:
                yield name, i + 1, WORKERS[(i + j) % len(WORKERS)]


def measure(command):
    # A file keeps stdout out of the wait4 path even if the CSV grows
    # beyond pipe capacity. Only startup through process exit is timed.
    with TemporaryDirectory() as work:
        path = Path(work) / "output.csv"
        with path.open("xb") as out:
            start = perf_counter()
            with subprocess.Popen(command, cwd=work, stdout=out) as proc:
                _, status, usage = os.wait4(proc.pid, 0)
                proc.returncode = os.waitstatus_to_exitcode(status)
                wall = perf_counter() - start
                if proc.returncode:
                    raise subprocess.CalledProcessError(proc.returncode, command)
        return path.read_bytes(), dict(
            wall_s=f"{wall:.9f}",
            user_s=f"{usage.ru_utime:.6f}",
            sys_s=f"{usage.ru_stime:.6f}",
            max_rss_kib=usage.ru_maxrss,
        )


def validate(data, name, batches):
    from check_fury_hybrid import CASES, COLUMNS, METRICS
    from check_rotation_report import number, require, rows

    expected = [(15, "low", 1)] if name == "single.csv" else CASES
    found = []
    for row in rows(data, name, COLUMNS):
        key = int(row["health"]), row["profile"], int(row["power"])
        found.append(key)
        settings = tuple(int(row[k]) for k in ("seed", "batches", "warmup", "cycles"))
        require(settings == (SEED, batches, WARMUP, CYCLES), f"{name} budget")
        values = {k: number(row[k], k) for k in ("dps", "se", *METRICS)}
        require(
            min(values.values()) >= 0
            and values["dps"] > 0
            and values["lightning_dps"] <= values["dps"]
            and values["avatar_uptime"] <= 1
            and (key[2] or values["power_procs_per_s"] == 0)
            and int(row["steps"]) >= batches * (WARMUP + CYCLES),
            f"{name} metrics",
        )
    require(found == expected, f"{name} case selection or order")


def run(binary, folder, repeats=3, batches=32):
    # Keep the entire measurement phase independent of the audit imports.
    if not sys.platform.startswith("linux"):
        raise ValueError("Linux wait4 and RSS required")
    if repeats < 1 or not 2 <= batches < 2**32:
        raise ValueError("invalid repeats or batches")
    binary = binary.resolve()
    folder.mkdir(parents=True, exist_ok=False)
    frozen = {}
    records = []
    for name, i, workers in schedule(repeats):
        command = [
            binary,
            *map(str, (workers, SEED, batches, WARMUP, CYCLES)),
            *MODES[name],
        ]
        data, usage = measure(command)
        if name not in frozen:
            frozen[name] = data
            with (folder / name).open("xb") as out:
                out.write(data)
        elif frozen[name] != data:
            raise ValueError(f"{name} changed with {workers} workers on repeat {i}")
        records.append(
            dict(
                file=name,
                repeat=i,
                repeats=repeats,
                workers=workers,
                batches=batches,
                **usage,
                sha256=sha256(data).hexdigest(),
            )
        )
    with (folder / MANIFEST).open("x", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=HEADER, lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)


def audit(folder):
    from check_rotation_report import number, require, rows

    require(
        {p.name for p in folder.glob("*.csv")} == {*MODES, MANIFEST},
        "unexpected CSV files",
    )
    records = list(rows((folder / MANIFEST).read_bytes(), MANIFEST, set(HEADER)))
    require(records, "empty measurements")
    repeats, batches = (int(records[0][k]) for k in ("repeats", "batches"))
    require(
        repeats > 0
        and 2 <= batches < 2**32
        and len(records) == len(WORKERS) * len(MODES) * repeats,
        "incomplete measurements",
    )
    data = {name: (folder / name).read_bytes() for name in MODES}
    for name, output in data.items():
        validate(output, name, batches)
    lines = data["batch.csv"].splitlines(keepends=True)
    require(data["single.csv"] == lines[0] + lines[6], "case 5 differs from batch")
    grouped = {}
    for r, (name, i, workers) in zip(records, schedule(repeats), strict=True):
        require(
            (
                r["file"],
                int(r["repeat"]),
                int(r["workers"]),
                int(r["repeats"]),
                int(r["batches"]),
            )
            == (name, i, workers, repeats, batches),
            "changed schedule or budget",
        )
        require(r["sha256"] == sha256(data[name]).hexdigest(), f"{name} digest")
        wall, user, system = (number(r[k], k) for k in PARAMS[:-1])
        rss = int(r["max_rss_kib"])
        require(
            wall > 0 and min(user, system) >= 0 and rss > 0, "invalid time or peak RSS"
        )
        grouped.setdefault((name, workers), []).append((wall, user, system, rss))
    # Read the saved Rust forecast only after all repeat digests are fixed.
    reference = {32: ARCHIVE, 128: EXTENDED}.get(batches)
    if reference is not None:
        require(
            data["batch.csv"] == reference.read_bytes(),
            "different archived Rust forecast",
        )
    return batches, grouped


def show(batches, grouped):
    print(f"seed={SEED} batches={batches} warmup={WARMUP} cycles={CYCLES}")
    print(
        "Прогноз для 15% low с Burst of Power совпал с вариантом 5 в пакете. Все повторы и потоки дали одинаковые прогнозы."
    )
    print(
        "Архив Rust совпал."
        if batches in (32, 128)
        else "Архив Rust доступен для 32 и 128 групп."
    )
    print(
        "file workers repeats",
        *(f"{k}_min/median/max" for k in PARAMS),
        "cpu_s_median",
        "wall_speedup",
    )
    for (name, workers), values in grouped.items():
        base = median(v[0] for v in grouped[name, 1])
        speedup = base / median(v[0] for v in values)
        print(
            name,
            workers,
            len(values),
            *(
                "/".join(f"{n:.6f}" for n in (min(col), median(col), max(col)))
                for col in zip(*values, strict=True)
            ),
            f"{median(user + system for _, user, system, _ in values):.6f}",
            f"{speedup:.3f}x",
        )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("folder", type=Path, nargs="?")
    parser.add_argument("--repeats", type=int)
    parser.add_argument("--batches", type=int)
    parser.add_argument("--check", type=Path, metavar="DIR")
    args = parser.parse_args(argv)
    if args.check:
        if any(
            v is not None
            for v in (args.binary, args.folder, args.repeats, args.batches)
        ):
            parser.error("--check accepts only DIR")
    elif not (args.binary and args.folder):
        parser.error("supply BINARY NEW_FOLDER or --check DIR")
    try:
        if not args.check:
            run(
                args.binary,
                args.folder,
                3 if args.repeats is None else args.repeats,
                32 if args.batches is None else args.batches,
            )
        show(*audit(args.check or args.folder))
    except (ValueError, OSError, csv.Error, subprocess.CalledProcessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
