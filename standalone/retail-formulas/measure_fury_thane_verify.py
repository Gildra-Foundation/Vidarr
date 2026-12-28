"""Cold Thane shortlist, fixed-seed full comparison and independent ranking."""

import argparse
import csv
from hashlib import sha256
from math import isclose, isfinite
from pathlib import Path
from statistics import mean, median
from measure_fury_storm_horizon import require
from measure_fury_storm_wounds import following_seed
from measure_hybrid_scaling import PARAMS, measure

SEEDS = (545033, 545063, 545087)
REFERENCE = 546017
N, M, CHECK = 512, 4096, 16384
FIELDS = "stage mask seed groups dps se gain_pct gain_se_pp rank contender lightning rampages claps rend".split()
META = ["job", "workers", "args", *PARAMS, "sha256"]


def jobs():
    # Keep the low words distinct. Confirmation moves only the high word.
    require(len({s % 2**32 for s in (*SEEDS, REFERENCE)}) == len(SEEDS) + 1, "streams")
    for i, seed in enumerate(SEEDS, 1):
        for mode in (("pick", "paired") if i % 2 else ("paired", "pick")):
            yield f"{mode}-{i}", 4, f"{mode} {seed} 4 {N} {M}"
    yield "serial", 1, f"paired {SEEDS[0]} 1 {N} {M}"
    for i, seed in enumerate(SEEDS, 1):
        yield f"full-{i}", 4, f"full {following_seed(seed, N)} 4 {M}"
    yield "reference", 4, f"full {REFERENCE} 4 {CHECK}"


def run(binary, folder):
    binary = binary.resolve(strict=True)
    folder.mkdir(parents=True)
    with (folder / "measurements.csv").open("x", newline="") as out:
        w = csv.writer(out, lineterminator="\n")
        w.writerow(META)
        for job, workers, args in jobs():
            data, stats = measure([binary, *args.split()])
            with (folder / f"{job}.tsv").open("xb") as dest:
                dest.write(data)
            w.writerow(
                [
                    job,
                    workers,
                    args,
                    *(stats[f] for f in PARAMS),
                    sha256(data).hexdigest(),
                ]
            )
            out.flush()
            print(job, stats["wall_s"], flush=True)


PAIR_FIELDS = "leader mask change_pct se_pp unpaired_se_pp".split()


def contrast(row, base, gain, se, label):
    ratio = row["dps"] / base["dps"]
    require(isclose(gain, 100 * (ratio - 1), abs_tol=1e-8), label)
    a = 100 * row["se"] / base["dps"]
    b = 100 * ratio * base["se"] / base["dps"]
    require(0 <= se and abs(a - b) - 1e-8 <= se <= a + b + 1e-8, label)
    return (a * a + b * b) ** 0.5


def ranking(lines, stage, masks, seed, groups, top, paired=False):
    data = {}
    for mask in masks:
        fields = next(lines)
        tag = (stage, mask)
        require(
            len(fields) == len(FIELDS)
            and fields[:4] == [stage, str(mask), str(seed), str(groups)],
            tag,
        )
        data[mask] = r = dict(zip(FIELDS[4:], map(float, fields[4:]), strict=True))
        require(
            all(map(isfinite, r.values()))
            and r["dps"] > r["lightning"] > 0
            and r["se"] > 0
            and r["rampages"] > 0,
            tag,
        )
        require((r["claps"] > 0 if mask & 4 else r["claps"] == 0), tag)
        require((r["rend"] > 0 if mask & 20 == 20 else r["rend"] == 0), tag)
        contrast(r, data[0], r["gain_pct"], r["gain_se_pp"], tag)
    require(data[0]["gain_pct"] == data[0]["gain_se_pp"] == 0, stage)
    ordered = sorted(data, key=lambda i: -data[i]["gain_pct"])
    cutoff = sorted(x["gain_pct"] - 2 * x["gain_se_pp"] for x in data.values())[-top]
    for i, mask in enumerate(ordered, 1):
        r = data[mask]
        contender = (paired and i <= 5) or r["gain_pct"] + 2 * r["gain_se_pp"] >= cutoff
        require(r["rank"] == i and r["contender"] == int(contender), (stage, mask))
    return data


def best(rows):
    return min(rows, key=lambda i: rows[i]["rank"])


def validate(data, args):
    lines = csv.reader(data.decode().splitlines(), delimiter="\t", strict=True)
    require(next(lines) == FIELDS, "rank header")
    mode, seed, _, count, *rest = args.split()
    seed = int(seed)
    paired = mode == "paired"
    if mode == "full":
        screen = {}
        final = ranking(lines, "full", range(32), seed, int(count), 1)
    else:
        screen = ranking(
            lines, "screen", range(32), seed, int(count), 1 if paired else 5, paired
        )
        kept = [k for k, r in screen.items() if not k or r["contender"]]
        final = ranking(
            lines, "verify", kept, following_seed(seed, int(count)), int(rest[0]), 1
        )
    contrasts = {}
    if paired:
        require(next(lines) == PAIR_FIELDS, "contrast header")
        leader = best(screen)
        for mask, r in final.items():
            row = next(lines)
            require(row[:2] == [str(leader), str(mask)] and len(row) == 5, mask)
            gain, se, independent = map(float, row[2:])
            marginal = contrast(r, final[leader], gain, se, mask)
            require(isclose(marginal, independent, abs_tol=1e-8), mask)
            if mask == leader:
                require(abs(gain) + se < 1e-8, mask)
            contrasts[mask] = (gain, se, independent)
    require(next(lines, None) is None, "trailing data")
    return screen, final, contrasts


def check(folder):
    trials = {}
    times = {}
    with (folder / "measurements.csv").open(newline="") as src:
        reader = csv.reader(src, strict=True)
        require(next(reader) == META, "timing header")
        for (job, workers, args), row in zip(jobs(), reader, strict=True):
            require(len(row) == len(META) and row[:3] == [job, str(workers), args], job)
            wall, user, sys, rss = map(float, row[3:-1])
            require(
                all(isfinite(x) and x >= 0 for x in (wall, user, sys, rss))
                and min(wall, user + sys, rss) > 0,
                job,
            )
            times[job] = wall, user + sys, rss / 1024
            data = (folder / (job + ".tsv")).read_bytes()
            require(sha256(data).hexdigest() == row[-1], job)
            trials[job] = validate(data, args)
    require(
        (folder / "serial.tsv").read_bytes() == (folder / "paired-1.tsv").read_bytes(),
        "workers",
    )
    reference = trials["reference"][1]
    first = best(reference)
    print("Independent leader", first, reference[first])
    for mode in ("full", "pick", "paired"):
        costs = [times[f"{mode}-{i}"] for i in range(1, len(SEEDS) + 1)]
        print(
            mode,
            "median wall, CPU, peak MiB",
            median(x[0] for x in costs),
            median(x[1] for x in costs),
            max(x[2] for x in costs),
        )
        if mode == "full":
            continue
        hits = wins = exact = 0
        differences = []
        for i in range(1, len(SEEDS) + 1):
            pilot, checked, pairs = trials[f"{mode}-{i}"]
            complete = trials[f"full-{i}"][1]
            for k, v in checked.items():
                for field in FIELDS[4:]:
                    if field not in ("rank", "contender"):
                        require(v[field] == complete[k][field], (mode, i, k, field))
                if k:
                    differences.append(abs(v["gain_pct"] - reference[k]["gain_pct"]))
            hits += pilot[first]["rank"] <= 5
            wins += first == best(checked)
            exact += best(checked) == best(complete)
            print(
                i,
                "verified",
                len(checked),
                "pilot",
                best(pilot),
                "first",
                best(checked),
                "gap pp",
                reference[first]["gain_pct"] - reference[best(checked)]["gain_pct"],
            )
            if pairs:
                runner = max(
                    (k for k in pairs if k != best(pilot)), key=lambda k: pairs[k][0]
                )
                print("closest challenger to frozen leader", runner, *pairs[runner])
        print(
            "top5, wins, matched, mean and max gain deviation pp",
            hits,
            wins,
            exact,
            mean(differences),
            max(differences),
        )
        print(
            "median matched speedup",
            median(
                times[f"full-{i}"][0] / times[f"{mode}-{i}"][0]
                for i in range(1, len(SEEDS) + 1)
            ),
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--run", type=Path, nargs=2, metavar=("BINARY", "NEW_FOLDER"))
    mode.add_argument("--check", type=Path)
    args = p.parse_args()
    if args.run:
        run(*args.run)
    check(args.run[1] if args.run else args.check)
