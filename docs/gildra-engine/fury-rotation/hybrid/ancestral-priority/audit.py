"""Recompute 120s weighted scores and single-draw dispersion from ordinary gear."""

from collections import Counter
import csv
from math import isclose, isfinite
from pathlib import Path
import sys


def load(path):
    with path.open() as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def verify_summary(folder):
    # The fixture also verifies every stream digest and the trial schedule.
    with (folder / "times.csv").open() as stream:
        groups = {}
        for row in csv.DictReader(stream):
            key = tuple(row[k] for k in ("mode", "race", "model", "workers"))
            wall = float(row["wall_s"]) * 1000
            cpu = (float(row["user_s"]) + float(row["sys_s"])) * 1000
            rss = int(row["max_rss_kib"])
            if not all(isfinite(x) and x > 0 for x in (wall, cpu, rss)):
                raise ValueError(f"invalid timing for {key}")
            groups.setdefault(key, []).append((wall, cpu, rss))
    summary = (folder / "summary.txt").read_text().splitlines()
    if len(groups) != 20 or len(summary) != 21:
        raise ValueError("partial timing groups")
    for line in summary[1:]:
        key, values = line.split()[:4], line.split()[4:]
        group = groups.pop(tuple(key))
        if len(group) != 5:
            raise ValueError("missing trials")
        wall, cpu, rss = [sorted(column) for column in zip(*group)]
        computed = [f"{x:.2f}" for x in (wall[0], wall[2], wall[4], cpu[2])]
        if values != [*computed, str(rss[-1])]:
            raise ValueError(f"summary mismatch for {key}")


def audit(folder):
    verify_summary(folder)
    scores = load(folder / "scores.tsv")
    controls = load(folder / "controls.tsv")
    pairs = Counter()
    seen = set()
    residual = Counter()
    worst = Counter()
    names = "CHMV"
    for row, other in zip(scores, controls, strict=True):
        fields = ("control", "branch", "row")
        key = tuple(row[k] for k in fields)
        if key in seen or key != tuple(other[k] for k in fields):
            raise ValueError(f"unmatched row {key}")
        seen.add(key)
        a, b = [int(other[k]) for k in ("a", "b")]
        if not (0 <= a < b < 4):
            raise ValueError(f"invalid rating pair for {key}")
        pairs[(row["control"], names[a] + names[b])] += 1
        for model in ("static", "enrage"):
            iron, first, second = [
                float(other[f"{model}_{suffix}"]) for suffix in ("iron", "a", "b")
            ]
            for race in ("dark_iron_dwarf", "maghar_orc"):
                name = f"{model}_{race}"
                base = float(row[name + "_base"])
                actual = float(row[name])
                if not all(
                    isfinite(x) and x > 0 for x in (base, actual, iron, first, second)
                ):
                    raise ValueError(key)
                if race == "dark_iron_dwarf":
                    expected = (112 * base + 8 * iron) / 120
                else:
                    expected = (105 * base + 7.5 * (first + second)) / 120
                    # A single random choice for the 15 s window has this
                    # exact relative standard deviation over the full 120 s.
                    worst[model] = max(
                        worst[model], 100 * abs(first - second) / (16 * expected)
                    )
                if not isclose(expected, actual, rel_tol=2e-12):
                    raise ValueError((key, name, actual, expected))
                residual[name] = max(residual[name], abs(actual / expected - 1))
    if seen != {
        (control, branch, str(i))
        for control in ("Elkardia", "Mid1", "Mid2")
        for branch in ("Slayer", "Thane")
        for i in range(128)
    }:
        raise ValueError("partial coverage")
    print("control pair count")
    for pair, count in sorted(pairs.items()):
        print(*pair, count)
    print("mode max_relative_residual")
    for key in sorted(residual):
        print(key, f"{residual[key]:.4g}")
    print("maghar_orc max_single_draw_sd_pct")
    for key in sorted(worst):
        print(key, f"{worst[key]:.6f}")


if __name__ == "__main__":
    audit(Path(sys.argv[1]))
