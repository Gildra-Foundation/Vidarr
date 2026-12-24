"""Marksmanship controls. Offline expectation and mandatory SimC final."""

from itertools import permutations
import argparse
import json
from pathlib import Path
import subprocess
import sys
import marks_batch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from retail_search.search import search
from retail_search.audit import audit
from retail_search.quality import measure

# A talent string alone cannot distinguish the two Radiant Edge controls.
BUILDS = marks_batch.BUILDS | {
    b: dict(talents=code, omnium_talents=marks_batch.RUNES)
    for b, code in marks_batch.OMNIUM.items()
}
LEVELS = (275, 281, 292, 295)
GRID = [(l, *r) for l in LEVELS for r in permutations((1050, 700, 400, 250))]
CACHE = Path("tests/marks_bows.json")
LIMITS = (500, 2000, 10000)
EXTENDED = LIMITS + (20000, 40000)
N = 3000
TRIALS = 800
SEEDS = {"hybrid": 72000000, "reference": 73000000}


def bows(sim):
    # Discard all combat observations during item extraction.
    return {
        str(l): list(marks_batch.sample(sim, l, GRID[0][1:], 71900000 + i, 2)[1:3])
        for i, l in enumerate(LEVELS)
    }


def budgets(build):
    # All looks are declared before sampling so the simultaneous threshold
    # covers later comparisons without discarding earlier finalist fights.
    return EXTENDED if build in (marks_batch.EXTRA | marks_batch.LOCK) else LIMITS


def grid(build):
    if build is None:
        return GRID
    if build in marks_batch.CALLING:
        sets = [(1020, 760, 420, 200), (950, 840, 370, 240)]
    elif build in marks_batch.TENSILE:
        sets = [(1010, 730, 470, 190), (960, 830, 360, 250)]
    elif build in marks_batch.TRUESHOT:
        sets = [(1040, 740, 410, 210), (970, 810, 380, 240)]
    elif build in marks_batch.LOCK:
        sets = [(990, 690, 460, 260), (1070, 770, 330, 230)]
    elif build in marks_batch.EXTRA:
        sets = [(1030, 720, 430, 220), (980, 820, 350, 250)]
    elif build in marks_batch.RAPID:
        sets = [(1080, 680, 440, 200), (930, 790, 420, 260)]
    else:
        sets = [(1120, 630, 460, 190), (960, 850, 370, 220)]
    return [(l, *r) for l in LEVELS for weights in sets for r in permutations(weights)]


def seed_for(mode, build):
    offset = {
        None: 0,
        "precise": 3000000,
        "critical": 5000000,
        "rapid": 9000000,
        "take_aim": 11000000,
        "no_scope": 16000000,
        "unload": 18000000,
        "both": 20000000,
        "lock": 26000000,
        "trueshot": 30000000,
        "tensile": 34000000,
        "calling": 39000000,
        **{
            name: 150000000 + i * 2000000
            for i, name in enumerate(marks_batch.EXPLOSIVE)
        },
        **{name: 240000000 + i * 2000000 for i, name in enumerate(marks_batch.FINISH)},
        **{name: 220000000 + i * 2000000 for i, name in enumerate(marks_batch.VOLUME)},
        **{name: 201000000 + i * 2000000 for i, name in enumerate(marks_batch.VISION)},
        **{name: 190000000 + i * 2000000 for i, name in enumerate(marks_batch.VOLLEY)},
        **{name: 170000000 + i * 2000000 for i, name in enumerate(marks_batch.KILL)},
        **{name: 120000000 + i * 2000000 for i, name in enumerate(marks_batch.AIM)},
        **{name: 101000000 + i * 2000000 for i, name in enumerate(marks_batch.QUIVER)},
        **{name: 81000000 + i * 2000000 for i, name in enumerate(marks_batch.FIRE)},
        **{name: 69000000 + i * 2000000 for i, name in enumerate(marks_batch.RESETS)},
        **{name: 49000000 + i * 2000000 for i, name in enumerate(marks_batch.MODS)},
    }[build]
    return SEEDS[mode] + offset


def predict(keys, build=None):
    rows = grid(build)
    return predict_rows([rows[k] for k in keys], build, seed_for("hybrid", build) - 1)


def predict_rows(rows, build, seed):
    data = json.loads(CACHE.read_text())
    lines = []
    for level, *ratings in rows:
        lines.append(" ".join(map(str, [*data[str(level)], *ratings])))
    trials = 6000 if build in marks_batch.LOCK else TRIALS
    sampled = build in marks_batch.CHANNELS
    out = subprocess.check_output(
        [
            "target/release/examples/marks_search",
            *([marks_batch.BUILDS[build]] if build else []),
            *([str(trials), str(seed)] if sampled else []),
            *(
                ["omnium_talents=" + marks_batch.RUNES]
                if build in marks_batch.OMNIUM
                else []
            ),
        ],
        input="\n".join(lines) + "\n",
        text=True,
    )
    if sampled:
        result = [
            dict(dps=float(d), se=float(se), n=int(n), seed=seed)
            for d, se, n in map(str.split, out.splitlines())
        ]
        if len(result) != len(rows) or any(s["n"] != trials for s in result):
            raise ValueError("Incomplete channel sampling")
        return result
    return [dict(dps=float(x), analytic=True, n=0, se=0) for x in out.splitlines()]


def path(mode, build=None):
    if build:
        return Path(f"sentinel_{build}_{mode}.json")
    return Path(f"marks_{mode}.json")


def sampler(sim, build, rows, data):

    def sample(k, n, seed):
        level, *ratings = rows[k]
        row = marks_batch.sample(sim, level, ratings, seed, n, build=build)
        if list(row[1:3]) != data[str(level)]:
            raise ValueError("Stale bow")
        return dict(n=n, seed=seed, dps=row[-2], se=row[-1])

    return sample


def run(sim, mode, build=None):
    rows = grid(build)
    data = json.loads(CACHE.read_text())
    sample = sampler(sim, build, rows, data)
    r = search(
        range(len(rows)),
        (lambda keys: predict(keys, build)) if mode == "hybrid" else None,
        sample,
        seed=seed_for(mode, build),
        budgets=budgets(build),
        reference_n=N,
        workers=4,
        split=True,
    )
    path(mode, build).write_text(
        json.dumps(
            dict(grid=rows, bows=data, talents=BUILDS.get(build), **r),
            indent=2,
            allow_nan=False,
        )
        + "\n"
    )
    print(
        mode,
        r["screen_seconds"],
        r["total_seconds"],
        r["final"]["shortlist"],
        r["final"]["remaining"],
        flush=True,
    )


def replay(mode, build=None):
    rows = grid(build)
    r = json.loads(path(mode, build).read_text())
    scores = {int(k): v for k, v in r["scores"].items()}
    if (
        list(map(tuple, r["grid"])) != rows
        or r.get("talents") != BUILDS.get(build)
        or r["bows"] != json.loads(CACHE.read_text())
        or list(scores) != list(range(len(rows)))
    ):
        raise ValueError("Grid")
    if mode == "hybrid":
        if predict(scores, build) != list(scores.values()):
            raise ValueError("Model replay")
    elif any(
        (v["n"], v["seed"]) != (N, seed_for(mode, build) + k) for k, v in scores.items()
    ):
        raise ValueError("Reference sample")
    if sorted(scores, key=lambda k: -scores[k]["dps"])[:5] != r["final"]["shortlist"]:
        raise ValueError("Shortlist")
    audit(r["final"], budgets(build), seed_for(mode, build) + len(rows), split=True)
    r["scores"] = scores
    return r


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("sim", nargs="?")
    parser.add_argument("mode", nargs="?", choices=[*SEEDS, "cache"])
    parser.add_argument("--build", choices=BUILDS)
    args = parser.parse_args()
    if not args.sim:
        print(measure(*(replay(m, args.build) for m in SEEDS), 0))
    elif not args.mode:
        parser.error("Expected SIMC MODE")
    elif args.mode == "cache":
        CACHE.write_text(json.dumps(bows(args.sim), indent=2) + "\n")
    else:
        run(args.sim, args.mode, args.build)
