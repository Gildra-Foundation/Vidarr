"""Fresh Sentinel gear searches to compare paired and independent SimC finals."""

import json
from pathlib import Path
import sys
import marks_search as m
from paired_iterations import Aligned
from retail_search.search import search
from retail_search.audit import audit

BASES = {
    "lock": (610, 680, 890, 220),
    "tensile": (650, 520, 990, 240),
    "calling": (510, 640, 980, 270),
}
METHODS = ("reference", "independent", "paired")
BLOCK = 250
LOOKS = (2000, 5000, 10000, 20000, 40000)


def grid(build):
    c, h, mast, v = BASES[build]
    return [
        [295, c + x, h, mast - x - y, v + y]
        for x in (0, -48, 48, -96, 96)
        for y in (0, 40, 80, 120)
    ]


def seed(build, method):
    if method == "packed":
        return 116100000 + list(BASES).index(build) * 100000
    return 115000000 + list(BASES).index(build) * 100000 + METHODS.index(method) * 10000


def predict(build, keys):
    rows = grid(build)
    return m.predict_rows([rows[k] for k in keys], build, seed(build, "reference") - 1)


def path(build, method):
    return Path(f"paired_{build}_{method}.json")


def run(sim, build, method):
    rows = grid(build)
    bows = json.loads(m.CACHE.read_text())
    kwargs = (
        dict(paired_block=BLOCK) if method in ("paired", "packed") else dict(split=True)
    )
    sample = (
        Aligned(sim, build, rows, bows)
        if method == "packed"
        else m.sampler(sim, build, rows, bows)
    )
    r = search(
        range(len(rows)),
        None if method == "reference" else lambda keys: predict(build, keys),
        sample,
        seed=seed(build, method),
        budgets=LOOKS if method in ("paired", "packed") else m.EXTENDED,
        reference_n=m.N,
        workers=4,
        **kwargs,
    )
    if method == "packed":
        r["processes"] = sample.jobs
    path(build, method).write_text(
        json.dumps(
            dict(grid=rows, bows=bows, talents=m.BUILDS[build], **r),
            indent=2,
            allow_nan=False,
        )
        + "\n"
    )
    print(
        build,
        method,
        r["total_seconds"],
        r["final"]["shortlist"],
        r["final"]["remaining"],
        flush=True,
    )


def replay(build, method):
    r = json.loads(path(build, method).read_text())
    rows = grid(build)
    start = seed(build, method)
    scores = {int(k): v for k, v in r["scores"].items()}
    reference = method == "reference"
    if (
        r["grid"] != rows
        or r["bows"] != json.loads(m.CACHE.read_text())
        or r["talents"] != m.BUILDS[build]
        or list(scores) != list(range(len(rows)))
        or r["method"] != ("reference" if reference else "model")
    ):
        raise ValueError("Invalid search")
    if reference:
        if any((v["seed"], v["n"]) != (start + k, m.N) for k, v in scores.items()):
            raise ValueError("SimC screen mismatch")
    elif list(scores.values()) != predict(build, scores):
        raise ValueError("Rust replay mismatch")
    f = r["final"]
    if sorted(scores, key=lambda k: -scores[k]["dps"])[:5] != f["shortlist"]:
        raise ValueError("Invalid finalists")
    if not 0 < r["screen_seconds"] <= r["total_seconds"] - f["seconds"] + 1e-8:
        raise ValueError("Timing")
    paired = method in ("paired", "packed")
    audit(
        f,
        LOOKS if paired else m.EXTENDED,
        start + len(rows),
        split=not paired,
        paired_block=BLOCK if paired else None,
    )
    if method == "packed":
        expected = []
        prev = 0
        active = f["shortlist"]
        for stage in f["rounds"]:
            stop = stage["limit"] // BLOCK
            for i in range(prev, stop, 2000 // BLOCK):
                expected.append(
                    dict(
                        seed=start + len(rows) + i,
                        blocks=min(2000 // BLOCK, stop - i),
                        keys=active,
                    )
                )
            active = stage["remaining"]
            prev = stop
        if expected != r["processes"]:
            raise ValueError("Unexpected SimC process grouping")
    r["scores"] = scores
    return r


def report(build):
    reference, old, new = (replay(build, mode) for mode in METHODS)
    if (
        old["scores"] != new["scores"]
        or old["final"]["shortlist"] != new["final"]["shortlist"]
    ):
        raise ValueError("Different finalists")
    for mode, r in zip(METHODS, (reference, old, new), strict=True):
        f = r["final"]
        print(
            build,
            mode,
            r["screen_seconds"],
            r["total_seconds"],
            f["seconds"],
            f["fights"],
            f["shortlist"],
            f["remaining"],
            [x["limit"] for x in f["rounds"]],
        )
    packed = replay(build, "packed")
    if packed["scores"] != new["scores"]:
        raise ValueError("Packed scores differ")
    f = packed["final"]
    print(
        "packed",
        f["remaining"],
        f["fights"],
        sum(len(x["keys"]) for x in packed["processes"]),
        f["seconds"],
        packed["total_seconds"],
        old["final"]["seconds"] / f["seconds"],
        reference["total_seconds"] / packed["total_seconds"],
    )
    print(
        "final speedup",
        old["final"]["seconds"] / new["final"]["seconds"],
        m.measure(new, reference, 0),
    )


if __name__ == "__main__":
    for build in BASES:
        if len(sys.argv) == 1:
            report(build)
        for method in sys.argv[2:]:
            run(sys.argv[1], build, method)
