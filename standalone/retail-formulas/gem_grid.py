"""Frozen gem × weapon candidates for equipped Slayer. Serial searches for wall time."""

import json
from itertools import product
from pathlib import Path
import subprocess
import sys
import approach as movement
import amethyst
import mid2_batch
import weapon_batch
from plate_search import search, audit, measure

PROFILES = {"MID1": weapon_batch, "MID2": mid2_batch}
RANKS = {"MID1": (8041, 7983), "MID2": (8689, 8688)}
LIMITS = (500, 2000, 10000)
TRIALS = 800
REFERENCE = 3000
MODES = ("hybrid", "reference")


def rows(profile):
    ranks = RANKS[profile]
    return list(product(amethyst.GEMS, ranks, ranks, range(2)))


def lines(profile):
    batch = PROFILES[profile]
    delta = amethyst.adjustments(profile)
    grid = rows(profile)
    keys = [batch.ROWS.index(row[1:]) for row in grid]
    raw = batch.lines(keys, full=True) if profile == "MID1" else batch.lines(keys)
    for (gem, *_), line in zip(grid, raw, strict=True):
        fields = line.split()
        ratings = [
            str(float(x) + y) for x, y in zip(fields[:4], delta[gem], strict=True)
        ]
        yield " ".join(ratings + fields[4:]) + "\n"


def predict(profile, keys, *, approach=False, pack=False):
    if list(keys) != list(range(len(rows(profile)))):
        raise ValueError("Unexpected grid")
    flag = "--trinket-effects" if profile == "MID1" else "--mid2"
    seed = seed_for(profile, "hybrid", approach, pack) - 1
    out = subprocess.check_output(
        [
            "target/release/examples/rage_search",
            "4",
            str(TRIALS),
            str(seed),
            "--native",
            "150",
            *(movement.rust() if approach else []),
            *(["--phases", "tests/five_targets.txt", "--area-probe"] if pack else []),
            flag,
            str(PROFILES[profile].PROFILE),
        ],
        input="".join(lines(profile)),
        text=True,
    )
    scores = [
        dict(dps=float(d), se=float(se), n=int(n), seed=seed)
        for d, se, n in map(str.split, out.splitlines())
    ]
    if any(s["n"] != TRIALS for s in scores):
        raise ValueError("Trials")
    return scores


def seed_for(profile, mode, approach=False, pack=False):
    if approach and pack:
        raise ValueError("Unsupported movement in pack probe")
    return (
        (60000000 if pack else 35000000 if approach else 24000000)
        + 2000000 * list(PROFILES).index(profile)
        + 1000000 * MODES.index(mode)
    )


def run(profile, mode, *, approach=False, pack=False):
    grid = rows(profile)
    batch = PROFILES[profile]

    def sample(i, n, seed):
        gem, *hands = grid[i]
        key = batch.ROWS.index(tuple(hands))
        if profile == "MID1":
            return batch.sample(
                key,
                n,
                seed,
                full=True,
                gem=gem,
                approach=approach,
                targets=5 if pack else 1,
            )
        return batch.sample(
            key, n, seed, gem=gem, approach=approach, targets=5 if pack else 1
        )

    score = (
        (lambda keys: predict(profile, keys, approach=approach, pack=pack))
        if mode == "hybrid"
        else None
    )
    r = search(
        range(len(grid)),
        score,
        sample,
        seed=seed_for(profile, mode, approach, pack),
        budgets=LIMITS,
        reference_n=REFERENCE,
        workers=4,
        split=True,
    )
    path(profile, mode, approach, pack).write_text(
        json.dumps(dict(profile=profile, rows=grid, **r), indent=2, allow_nan=False)
        + "\n"
    )
    print(
        profile,
        mode,
        r["screen_seconds"],
        r["total_seconds"],
        r["final"]["shortlist"],
        r["final"]["remaining"],
        flush=True,
    )


def path(profile, mode, approach=False, pack=False):
    if pack:
        return Path(f"pack5_{profile}_{mode}.json")
    if approach:
        return Path(f"approach_{profile}_{mode}.json")
    return Path(f"gems_{profile}_{mode}.json")


def replay(profile, mode, *, approach=False, pack=False):
    r = json.loads(path(profile, mode, approach, pack).read_text())
    grid = rows(profile)
    if r["profile"] != profile or list(map(tuple, r["rows"])) != grid:
        raise ValueError("Grid")
    scores = {int(k): v for k, v in r["scores"].items()}
    seed = seed_for(profile, mode, approach, pack)
    if list(scores) != list(range(len(grid))) or any(
        (row["n"], row["seed"])
        != ((TRIALS, seed - 1) if mode == "hybrid" else (REFERENCE, seed + i))
        for i, row in scores.items()
    ):
        raise ValueError("Trials")
    if mode == "hybrid" and predict(
        profile, scores, approach=approach, pack=pack
    ) != list(scores.values()):
        raise ValueError("Replay")
    if sorted(scores, key=lambda i: -scores[i]["dps"])[:5] != r["final"]["shortlist"]:
        raise ValueError("Shortlist")
    audit(r["final"], LIMITS, seed + len(grid), split=True)
    r["scores"] = scores
    return r


if __name__ == "__main__":
    if sys.argv[1:] == ["--approach"]:
        print(measure(*(replay("MID2", m, approach=True) for m in MODES), 0))
    elif sys.argv[1:] in ([], ["--pack"]):
        for profile in PROFILES:
            baseline = rows(profile).index(
                (240900, 8041, 7983, 0)
                if profile == "MID1"
                else (240900, 8689, 8689, 0)
            )
            print(
                profile,
                measure(
                    *(replay(profile, m, pack="--pack" in sys.argv) for m in MODES),
                    baseline,
                ),
            )
    else:
        run(
            sys.argv[2],
            sys.argv[3],
            approach="--approach" in sys.argv,
            pack="--pack" in sys.argv,
        )
