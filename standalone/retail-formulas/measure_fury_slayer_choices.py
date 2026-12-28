"""Cold Slayer choice comparisons. --check reads frozen predictions only."""

import argparse
import csv
from hashlib import sha256
from math import hypot, isclose, isfinite
from pathlib import Path
from statistics import mean, median

from measure_fury_storm_horizon import require
from measure_fury_storm_wounds import following_seed
from measure_hybrid_scaling import PARAMS, measure

PROFILES = ("MID1", "MID2")
SEEDS = (510013, 510019, 510031)
REFERENCE = 510047
SCREEN, CONFIRM, CHECK = 512, 4096, 16384
FIELDS = "stage mask seed groups dps se brutal blade unhinged gushing bath rampages decisions gain_pct gain_se_pp rank contender".split()
META = ("profile", "trial", "workers", "mode", "seed", "groups", *PARAMS, "sha256")


def schedule():
    # Finish all recommendations before measuring the separate reference.
    for i, seed in enumerate(SEEDS, 1):
        for profile in PROFILES:
            yield profile, i, 4, "pick", seed, SCREEN
            methods = ("full", "separate") if i % 2 else ("separate", "full")
            for mode in methods:
                yield profile, i, 4, mode, following_seed(seed, SCREEN), CONFIRM
    for profile in PROFILES:
        yield profile, 1, 1, "pick", SEEDS[0], SCREEN
    for profile in PROFILES:
        yield profile, 0, 4, "full", REFERENCE, CHECK


def name(profile, trial, workers, mode, *_):
    return f"{profile}-{trial}-{workers}-{mode}.csv"


def run(binary, folder):
    folder.mkdir(parents=True, exist_ok=False)
    with (folder / "measurements.csv").open("x", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(META)
        for job in schedule():
            profile, _, workers, mode, seed, groups = job
            command = [
                binary.resolve(),
                profile,
                mode,
                str(seed),
                str(workers),
                str(groups),
            ]
            if mode == "pick":
                command.append(str(CONFIRM))
            data, stats = measure(command)
            (folder / name(*job)).write_bytes(data)
            writer.writerow(
                [*job, *(stats[k] for k in PARAMS), sha256(data).hexdigest()]
            )
            out.flush()
            print(name(*job), stats["wall_s"], flush=True)


MASKS = range(8)
FORECAST = FIELDS[4:13]
PAIRED = FIELDS[13:15]


def table(data, fields):
    rows = csv.reader(data.decode("ascii").splitlines(), strict=True)
    require(next(rows, None) == list(fields), "header")
    return [dict(zip(fields, r, strict=True)) for r in rows]


def standings(rows, masks, stage, seed, groups, job):
    estimates = {}
    for row, mask in zip(rows, masks, strict=True):
        tag = job, stage, mask
        require(
            tuple(row.values())[:4] == (stage, str(mask), str(seed), str(groups)), tag
        )
        x = {k: float(row[k]) for k in FORECAST}
        require(all(isfinite(v) and v >= 0 for v in x.values()), tag)
        require(min(x["dps"], x["rampages"], x["decisions"]) > 0, tag)
        require(
            sum(x[k] for k in ("brutal", "blade", "unhinged", "gushing", "bath"))
            <= x["dps"],
            tag,
        )
        require((x["brutal"] > 0) == bool(mask & 1), tag)
        # Bit 2 swaps two movement talents in stationary melee.
        if mask & 4 and mask - 4 in estimates:
            require(all(x[k] == estimates[mask - 4][k] for k in FORECAST), tag)
        estimates[mask] = x
        if stage == "separate":
            require(all(row[k] == "" for k in FIELDS[13:]), tag)
            continue
        gain, error = (float(row[k]) for k in PAIRED)
        require(isfinite(gain) and isfinite(error) and error >= 0, tag)
        if mask == 0:
            require(gain == error == 0, tag)
        base = estimates[0]
        ratio = x["dps"] / base["dps"]
        require(isclose(gain, 100 * (ratio - 1), abs_tol=1e-8), tag)
        # With paired samples the unknown correlation must be in [-1, 1].
        a = 100 * x["se"] / base["dps"]
        b = 100 * ratio * base["se"] / base["dps"]
        require(abs(a - b) - 1e-8 <= error <= a + b + 1e-8, tag)
        x.update(
            gain_pct=gain,
            gain_se_pp=error,
            rank=int(row["rank"]),
            contender=int(row["contender"]),
        )
    if stage != "separate":
        top = 5 if stage == "screen" else 1
        ordered = sorted(estimates.values(), key=lambda x: -x["gain_pct"])
        cutoff = sorted(x["gain_pct"] - 2 * x["gain_se_pp"] for x in ordered)[-top]
        for rank, x in enumerate(ordered, 1):
            keep = x["gain_pct"] + 2 * x["gain_se_pp"] >= cutoff
            require(
                x["rank"] == rank and x["contender"] == int(keep), (job, stage, rank)
            )
    return estimates


def validate(job, data):
    _, _, _, mode, seed, groups = job
    rows = table(data, FIELDS)
    if mode != "pick":
        return standings(rows, MASKS, mode, seed, groups, job)
    screen = standings(rows[:8], MASKS, "screen", seed, groups, job)
    # Baseline zero is required for paired estimates even outside the cut.
    selected = [k for k in MASKS if not k or screen[k]["contender"]]
    verify = standings(
        rows[8:], selected, "verify", following_seed(seed, groups), CONFIRM, job
    )
    return screen, verify


def load(folder):
    measurements = table((folder / "measurements.csv").read_bytes(), META)
    results, costs, digests = {}, {}, {}
    for job, meta in zip(schedule(), measurements, strict=True):
        profile, trial, workers, mode, seed, groups = job
        require(tuple(meta.values())[:6] == tuple(map(str, job)), job)
        wall, user, system, rss = (float(meta[k]) for k in PARAMS)
        require(
            all(
                isfinite(n) and n >= 0 for n in (wall, user, system, user + system, rss)
            )
            and min(wall, user + system, rss) > 0,
            job,
        )
        payload = (folder / name(*job)).read_bytes()
        digest = sha256(payload).hexdigest()
        require(digest == meta["sha256"], ("sha256", job))
        require(
            digests.setdefault((profile, mode, seed, groups), digest) == digest,
            ("workers", job),
        )
        key = profile, trial, workers, mode
        costs[key] = wall, user + system, rss / 1024
        results[key] = validate(job, payload)
    for profile in PROFILES:
        for i in range(1, len(SEEDS) + 1):
            full = results[profile, i, 4, "full"]
            for mode in ("separate", "pick"):
                comparison = results[profile, i, 4, mode]
                if mode == "pick":
                    comparison = comparison[1]
                for mask, x in comparison.items():
                    # Subset ranks and contender flags can legitimately differ.
                    for field in FORECAST + (PAIRED if mode == "pick" else []):
                        require(
                            x[field] == full[mask][field],
                            (profile, i, mode, mask, field),
                        )
    return results, costs


def winner(rows):
    return next(k for k, x in rows.items() if x["rank"] == 1)


def summarize(profile, results, costs):
    trials = range(1, len(SEEDS) + 1)
    times = {
        mode: [costs[profile, i, 4, mode] for i in trials]
        for mode in ("pick", "full", "separate")
    }
    times["serial"] = [costs[profile, 1, 1, "pick"]]
    times["reference"] = [costs[profile, 0, 4, "full"]]
    for mode, values in times.items():
        wall, cpu, rss = zip(*values)
        print(
            profile,
            mode,
            "median wall s",
            median(wall),
            "CPU s",
            median(cpu),
            "peak MiB",
            max(rss),
        )
    for mode, base in (("full", "pick"), ("separate", "pick"), ("separate", "full")):
        ratios = [
            median(a[j] / b[j] for a, b in zip(times[mode], times[base], strict=True))
            for j in (0, 1)
        ]
        print(profile, f"{mode}/{base} median paired wall and CPU ratios", *ratios)
    print(
        profile,
        "first seed 1/4 worker wall ratio",
        times["serial"][0][0] / times["pick"][0][0],
    )
    ref = results[profile, 0, 4, "full"]
    best = winner(ref)
    print(
        profile,
        "reference winner",
        best,
        "top 5",
        sorted(ref, key=lambda k: ref[k]["rank"])[:5],
        "2 SE contenders",
        [k for k, x in ref.items() if x["contender"]],
    )
    picks = [results[profile, i, 4, "pick"] for i in trials]
    for stage, batches in (
        ("screen", [s for s, _ in picks]),
        ("verify", [v for _, v in picks]),
        ("full", [results[profile, i, 4, "full"] for i in trials]),
    ):
        dps, gains, errors = [], [], []
        for batch in batches:
            for k, x in batch.items():
                dps.append(abs(100 * (x["dps"] / ref[k]["dps"] - 1)))
                if k:
                    gains.append(abs(x["gain_pct"] - ref[k]["gain_pct"]))
                    errors.append(hypot(x["gain_se_pp"], ref[k]["gain_se_pp"]))
        print(
            profile,
            stage,
            "mean/max absolute DPS %",
            mean(dps),
            max(dps),
            "gain pp",
            mean(gains),
            max(gains),
            "mean combined SE pp",
            mean(errors),
        )
    hits = []
    for i, (screen, verify) in enumerate(picks, 1):
        chosen = winner(verify)
        matched = winner(results[profile, i, 4, "full"])
        print(
            profile,
            i,
            "screen top 5",
            sorted(screen, key=lambda k: screen[k]["rank"])[:5],
            "verified",
            list(verify),
            "pick",
            chosen,
            "matched winner",
            matched,
            "reference loss pp",
            ref[best]["gain_pct"] - ref[chosen]["gain_pct"],
        )
        hits.append(
            (
                screen[best]["rank"] <= 5,
                best in verify,
                chosen == best,
                chosen == matched,
            )
        )
    return tuple(map(sum, zip(*hits)))


def check(folder):
    results, costs = load(folder)
    counts = [summarize(p, results, costs) for p in PROFILES]
    print(
        "Reference winner in top 5 / verified / first, matched winner first",
        tuple(map(sum, zip(*counts))),
        "of",
        len(SEEDS) * len(PROFILES),
    )
    print(
        "Trials share one independent reference per profile. SE covers sampling uncertainty only."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--run", type=Path, nargs=2, metavar=("BINARY", "NEW_FOLDER"))
    mode.add_argument("--check", type=Path, metavar="DIR")
    args = parser.parse_args()
    if args.run:
        run(*args.run)
    check(args.check or args.run[1])
