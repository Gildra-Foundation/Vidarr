"""Remeasure both Rust batches in fresh processes and audit the frozen predictions."""

import argparse
from pathlib import Path

from check_rotation_report import DEFAULT, require
import measure_fury_anger as anger
from measure_fury_cooldowns import MANIFEST, manifest, measure, write


def run(binary, folder):
    folder.mkdir(parents=True, exist_ok=False)
    records = []
    for health, name in anger.SERIES.files.items():
        phase = ["--execute"] if health == 15 else []
        records.append(measure([binary, "5", "--anger", *phase], folder / name))
    with (folder / MANIFEST).open("x", newline="") as stream:
        write(stream, records)


def audit(folder, repeat):
    old, _ = anger.audit(folder)
    first, last = anger.SERIES.files.values()
    new = manifest(repeat, [repeat / first], last)
    original, measured = anger.predictions(folder), anger.predictions(repeat)
    require(original.keys() == measured.keys(), "different controls")
    for key, row in original.items():
        same = measured[key]
        for field in row.keys() - {"prediction_sha256", "residual"}:
            require(row[field] == same[field], f"{key} changed {field}")
        for sample in (row, same):
            require(0.0 <= float(sample["residual"]) <= 1e-10, f"{key} residual")
    for before, after in zip(old[:2], new, strict=True):
        print(
            f"{before['file']}  {before['seconds']} → {after['seconds']} с  {after['max_rss_kib']} КиБ"
        )
    print(
        f"Совпали все выводимые показатели для {len(original)} вариантов, невязка проверена отдельно."
    )
    return new


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", nargs="?", type=Path, default=DEFAULT / "anger")
    parser.add_argument("--run", type=Path, help="release fury_rotation binary")
    parser.add_argument("--repeat", type=Path, help="repeat measurements directory")
    args = parser.parse_args()
    repeat = args.repeat or args.folder / "speed"
    if args.run:
        run(args.run.resolve(), repeat)
    audit(args.folder, repeat)
