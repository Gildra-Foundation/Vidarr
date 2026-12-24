"""Frozen gem × weapon candidates for equipped Slayer. Serial searches for wall time."""

import argparse
import json
from itertools import product
from pathlib import Path
import subprocess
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


def phase_args(targets):
    if targets == 1:
        return []
    schedule = Path({2: "tests/two_targets.txt", 5: "tests/five_targets.txt"}[targets])
    if list(map(int, schedule.read_text().split())) != [
        150000,
        0,
        1,
        *range(1, targets + 1),
    ]:
        raise ValueError("Phase mismatch")
    return ["--phases", str(schedule), "--area-probe"]


def predict(profile, keys, *, approach=False, targets=1):
    if list(keys) != list(range(len(rows(profile)))):
        raise ValueError("Unexpected grid")
    flag = "--trinket-effects" if profile == "MID1" else "--mid2"
    seed = seed_for(profile, "hybrid", approach, targets) - 1
    out = subprocess.check_output(
        [
            "target/release/examples/rage_search",
            "4",
            str(TRIALS),
            str(seed),
            "--native",
            "150",
            *(movement.rust() if approach else []),
            *phase_args(targets),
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


def seed_for(profile, mode, approach=False, targets=1):
    if targets not in (1, 2, 5):
        raise ValueError("Unsupported targets")
    if approach and targets != 1:
        raise ValueError("Unsupported movement in pack probe")
    return (
        (
            65000000
            if targets == 2
            else 60000000 if targets == 5 else 35000000 if approach else 24000000
        )
        + 2000000 * list(PROFILES).index(profile)
        + 1000000 * MODES.index(mode)
    )


def run(profile, mode, *, approach=False, targets=1):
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
                targets=targets,
            )
        return batch.sample(key, n, seed, gem=gem, approach=approach, targets=targets)

    score = (
        (lambda keys: predict(profile, keys, approach=approach, targets=targets))
        if mode == "hybrid"
        else None
    )
    r = search(
        range(len(grid)),
        score,
        sample,
        seed=seed_for(profile, mode, approach, targets),
        budgets=LIMITS,
        reference_n=REFERENCE,
        workers=4,
        split=True,
    )
    path(profile, mode, approach, targets).write_text(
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


def path(profile, mode, approach=False, targets=1):
    if targets != 1:
        return Path(f"pack{targets}_{profile}_{mode}.json")
    if approach:
        return Path(f"approach_{profile}_{mode}.json")
    return Path(f"gems_{profile}_{mode}.json")


def replay(profile, mode, *, approach=False, targets=1):
    r = json.loads(path(profile, mode, approach, targets).read_text())
    grid = rows(profile)
    if r["profile"] != profile or list(map(tuple, r["rows"])) != grid:
        raise ValueError("Grid")
    scores = {int(k): v for k, v in r["scores"].items()}
    seed = seed_for(profile, mode, approach, targets)
    if list(scores) != list(range(len(grid))) or any(
        (row["n"], row["seed"])
        != ((TRIALS, seed - 1) if mode == "hybrid" else (REFERENCE, seed + i))
        for i, row in scores.items()
    ):
        raise ValueError("Trials")
    if mode == "hybrid" and predict(
        profile, scores, approach=approach, targets=targets
    ) != list(scores.values()):
        raise ValueError("Replay")
    if sorted(scores, key=lambda i: -scores[i]["dps"])[:5] != r["final"]["shortlist"]:
        raise ValueError("Shortlist")
    audit(r["final"], LIMITS, seed + len(grid), split=True)
    r["scores"] = scores
    return r


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("sim", nargs="?")
    parser.add_argument("profile", nargs="?", choices=PROFILES)
    parser.add_argument("mode", nargs="?", choices=MODES)
    scenario = parser.add_mutually_exclusive_group()
    scenario.add_argument("--approach", action="store_true")
    scenario.add_argument(
        "--pack", dest="targets", action="store_const", const=5, default=1
    )
    scenario.add_argument("--pair", dest="targets", action="store_const", const=2)
    args = parser.parse_args()
    if args.sim:
        if not args.mode:
            parser.error("Expected SIMC PROFILE MODE")
        run(args.profile, args.mode, approach=args.approach, targets=args.targets)
    else:
        profiles = ("MID2",) if args.approach else PROFILES
        for profile in profiles:
            baseline = rows(profile).index(
                (240900, 8041, 7983, 0)
                if profile == "MID1"
                else (240900, 8689, 8689, 0)
            )
            print(
                profile,
                measure(
                    *(
                        replay(profile, m, approach=args.approach, targets=args.targets)
                        for m in MODES
                    ),
                    baseline,
                ),
            )
