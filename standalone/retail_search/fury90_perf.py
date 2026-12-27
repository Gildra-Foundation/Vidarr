"""One-worker A/B test of full release rage_search stdout, including standard errors."""

import argparse
from contextlib import chdir
from hashlib import sha256
from pathlib import Path
import resource
from statistics import median
import subprocess
import sys
import tempfile
import time

from .fury90_combat import control, line
from .fury90_inputs import inventory
from .fury_rank import retained
from .fury_slot_combat import _owned, encode, profile

SAMPLE = "0a0d0993ff383fb6e59145ea55769932c922a979b49ce0bd227aaf7d9deb5bd0"
RAID = (
    "--native",
    "120",
    "--bloodlust-ms",
    "0",
    "--raid",
    "combined,skyfury",
    "--provisions",
    "--market-effects",
)
FORMULAS = Path(__file__).resolve().parents[1] / "retail-formulas"


def sample(root, gear):
    rows = {line(gear, {})}
    for _, _, picks in inventory(root):
        rows.update(line(gear, {p.slot: p.item}) for p in picks if p.item)
    selected = sorted(rows, key=lambda x: sha256(x.encode()).digest())[:192]
    data = "".join(selected).encode()
    if sha256(data).hexdigest() != SAMPLE:
        raise ValueError("M82 sample changed")
    return data


def cpu():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime + usage.ru_stime


def score(exe, trials, options, data):
    start_cpu = cpu()
    start = time.perf_counter()
    result = subprocess.run(
        [exe, "1", str(trials), "171301", *options],
        input=data,
        capture_output=True,
        check=True,
    )
    elapsed = time.perf_counter() - start
    cost = cpu() - start_cpu
    for _, row in zip(data.splitlines(), result.stdout.splitlines(), strict=True):
        dps, se, n = row.split()
        if (
            int(n) != trials
            or not 0 < float(dps) < float("inf")
            or not 0 <= float(se) < float("inf")
        ):
            raise ValueError("unexpected score")
    return result, cost, elapsed


def compare(exes, data, actor):
    for trials in (2, 8, 32):
        costs = [[], []]
        times = [[], []]
        expected = None
        for order in ((0, 1), (1, 0)) * 2:
            for i in order:
                result, cost, elapsed = score(exes[i], trials, (*RAID, actor), data)
                if (
                    result.stderr.strip()
                    != b"Fury market inputs 192 distinct fights 189"
                ):
                    raise ValueError(result.stderr)
                if expected is not None and result.stdout != expected:
                    raise ValueError(f"output changed at {trials} trials")
                expected = result.stdout
                costs[i].append(cost)
                times[i].append(elapsed)
        print(trials, sha256(expected).hexdigest(), flush=True)
        for label, values in (("CPU", costs), ("wall", times)):
            old, new = map(median, values)
            print(f"{label} {old:.6f} -> {new:.6f} s, {old / new:.3f}x", flush=True)


def controls(root, exes, actor):
    def check(name, options, data):
        before, after = [score(exe, 32, options, data)[0].stdout for exe in exes]
        if before != after:
            raise ValueError(f"{name} scores changed")
        print(name, len(before.splitlines()), sha256(before).hexdigest(), flush=True)

    actor.write_text(profile())
    owned = retained(encode(_owned(root / "m60/coated.txt")), [], venom=True)
    check("M52", (*RAID, actor), owned.encode())
    # No imported talents, uses the embedded tests/rage.simc priority.
    check("Human", (), (" ".join(owned.split()[:12]) + "\n").encode())
    # The original grid reader resolves all of its frozen fixture paths here.
    with chdir(FORMULAS):
        sys.path.insert(0, str(FORMULAS))
        try:
            import gem_grid
        finally:
            sys.path.pop(0)
        for name, flag in (("MID1", "--trinket-effects"), ("MID2", "--mid2")):
            data = "".join(gem_grid.lines(name)).encode()
            for targets in (1, 5):
                options = (
                    "--native",
                    "150",
                    *gem_grid.phase_args(targets),
                    flag,
                    gem_grid.PROFILES[name].PROFILE,
                )
                check(f"{name}/{targets}", options, data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    exes = args.before.resolve(), args.after.resolve()
    with tempfile.TemporaryDirectory(dir=root / "m82") as work:
        actor = Path(work) / "actor.simc"
        controls(root, exes, actor)
        text, gear = control()
        actor.write_text(text)
        compare(exes, sample(root, gear), actor)


if __name__ == "__main__":
    main()
