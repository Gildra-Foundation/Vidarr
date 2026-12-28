"""Audit one additional round for unresolved variable-speed Slayer rankings.

Keep each cold process's raw TSVs. Open the independent reference only after
all predictions are on disk. A singleton verification needs no third round.
"""

import argparse
import csv
from hashlib import sha256
from math import hypot, isfinite
from pathlib import Path
from statistics import median, mean

import measure_fury_slayer_verify as v
from measure_fury_storm_horizon import read, require
from measure_hybrid_scaling import PARAMS, measure

REFINE = 16_384
TRIALS = tuple(c for c in v.schedule(haste=True) if c.trial.isdigit())


def contenders(rows):
    return [k for k, x in rows.items() if x["contender"]]


def validate(c, dest):
    stages = [dest / "screen.tsv", dest / "verify.tsv"]
    data = [path.read_bytes() for path in stages]
    _, verify = v.validate(c, data, haste=True)
    digest = sha256(b"".join(data))
    initial = digest.hexdigest()
    final = verify
    if len(contenders(verify)) > 1:
        stages.append(dest / "refine.tsv")
        seed = v.following_seed(c.seed, v.SCREEN + v.VERIFY)
        labels = [k for k, x in verify.items() if k == "0" or x["contender"]]
        extra = stages[-1].read_bytes()
        final = v.standings(extra, labels, seed, REFINE, 1, (c, "refine"), haste=True)
        digest.update(extra)
    require(set(dest.iterdir()) == set(stages), c)
    return initial, digest.hexdigest(), final


def destination(folder, c):
    return folder / f"{c.profile}-{c.trial}"


def run(binary, folder, distributed=False):
    binary = binary.resolve(strict=True)
    folder = folder.resolve()  # measure() runs the binary in a temporary directory.
    folder.mkdir(parents=True, exist_ok=False)
    with (folder / "measurements.csv").open("x", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(v.META)
        for c in TRIALS:
            dest = destination(folder, c)
            stdout, perf = measure(
                [
                    binary,
                    c.profile,
                    str(c.seed),
                    str(c.workers),
                    dest,
                    "refine",
                    "haste",
                    *(["distributed"] if distributed else []),
                ]
            )
            require(not stdout, c)
            _, digest, _ = validate(c, dest)
            writer.writerow([*c, *(perf[k] for k in PARAMS), digest])
            stream.flush()
            print(*c, perf["wall_s"], flush=True)


def check(folder, prior):
    past, _ = v.load(prior, haste=True)
    hashes = {
        (r["profile"], r["trial"]): r["sha256"]
        for r in read(prior / "measurements.csv", v.META)
    }
    results = {p: [] for p in v.PROFILES}
    timings = read(folder / "measurements.csv", v.META)
    for c, timing in zip(TRIALS, timings, strict=True):
        require(tuple(timing.values())[:4] == tuple(map(str, c)), c)
        wall, user, system, rss = (float(timing[k]) for k in PARAMS)
        require(
            all(isfinite(t) and t >= 0 for t in (wall, user, system, rss))
            and min(wall, user + system, rss) > 0,
            c,
        )
        initial, digest, final = validate(c, destination(folder, c))
        key = c.profile, c.trial
        require(initial == hashes[key], (c, "prior screen and verify"))
        require(digest == timing["sha256"], (c, "forecast hash"))
        _, verify = past[key]
        ref = past[c.profile, "reference"]
        winner = min(ref, key=lambda k: ref[k]["rank"])
        pick = min(final, key=lambda k: final[k]["rank"])
        band = contenders(final)
        errors = [
            abs(x["gain_pct"] - ref[k]["gain_pct"])
            for k, x in final.items()
            if k != "0"
        ]
        results[c.profile].append(
            (
                wall,
                user + system,
                rss,
                pick == winner,
                winner in band,
                len(band) > 1,
                errors,
            )
        )
        print(
            *key,
            "verified contenders",
            contenders(verify),
            "final pick",
            pick,
            "final 2 SE contenders",
            band,
            "reference winner",
            winner,
            "reference loss pp",
            ref[winner]["gain_pct"] - ref[pick]["gain_pct"],
        )
        for k, x in final.items():
            if k != "0":
                print(
                    " ",
                    k,
                    "gain pp / SE",
                    x["gain_pct"],
                    x["gain_se_pp"],
                    "reference gain pp",
                    ref[k]["gain_pct"],
                    "combined SE pp",
                    hypot(x["gain_se_pp"], ref[k]["gain_se_pp"]),
                )
    for p, rows in results.items():
        wall, cpu, rss, hits, covered, ties, errors = zip(*rows)
        gains = [e for batch in errors for e in batch]
        print(
            p,
            "median cold wall s",
            median(wall),
            "CPU s",
            median(cpu),
            "peak MiB",
            max(rss) / 1024,
            "reference wins / in band / unresolved",
            sum(hits),
            sum(covered),
            sum(ties),
            "of",
            len(rows),
            "mean/max absolute gain error pp",
            mean(gains),
            max(gains),
        )
    print(
        "All screen and verify hashes match. Each profile shares one independent reference."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--run", type=Path, nargs=2, metavar=("BINARY", "NEW_DIR"))
    mode.add_argument("--check", type=Path, metavar="DIR")
    parser.add_argument("--prior", type=Path, required=True)
    parser.add_argument(
        "--distributed",
        action="store_true",
        help="use the Bladestorm retry distribution",
    )
    args = parser.parse_args()
    if args.run:
        run(*args.run, distributed=args.distributed)
    check(args.check or args.run[1], args.prior)
