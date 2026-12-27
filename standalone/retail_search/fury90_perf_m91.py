"""M91. One-worker comparison at the archived Slayer's actual first-pass depth."""

import argparse
from hashlib import sha256
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from .fury90_combat import control
from .fury90_perf import RAID, sample, score
from .fury_report import write


def compare(before, after, data, actor):
    """Run each order once. Compare the entire ordered stream including stderr."""
    expected = None
    rows = []
    for order, pair in enumerate(((before, after), (after, before)), 1):
        for exe in pair:
            result, cpu, elapsed = score(exe, 10, (*RAID, actor), data)
            if result.stderr.strip() != b"Fury market inputs 192 distinct fights 189":
                raise ValueError("different Slayer combat inputs")
            if expected is not None and (result.stdout, result.stderr) != expected:
                raise ValueError("combat estimates, order or sample count changed")
            expected = result.stdout, result.stderr
            rows.append(
                dict(
                    pair=order,
                    build="before" if exe == before else "after",
                    inputs=192,
                    distinct=189,
                    trials=10,
                    cpu_s=cpu,
                    wall_s=elapsed,
                    stdout_sha256=sha256(result.stdout).hexdigest(),
                )
            )
    return rows


def run(root, before, after, output):
    if before.samefile(after):
        raise ValueError("expected separate release builds")
    text, gear = control()
    with TemporaryDirectory() as temp:
        actor = Path(temp) / "actor.simc"
        actor.write_text(text)
        rows = compare(before, after, sample(root, gear), actor)
    write(output, rows)
    for field in ("cpu_s", "wall_s"):
        a, b = (
            median(row[field] for row in rows if row["build"] == label)
            for label in ("before", "after")
        )
        print(f"{field} {a:.5f} -> {b:.5f}, {a/b:.3f}x")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "before", "after", "output"):
        p.add_argument(name, type=lambda s: Path(s).resolve())
    run(**vars(p.parse_args()))
