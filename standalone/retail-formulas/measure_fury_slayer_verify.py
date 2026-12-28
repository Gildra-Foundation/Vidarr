"""Cold screening and confirmation of MID Slayer talent builds.

Run all predictions before the independent all-build reference. --match adds
all-build trials on the same confirmation streams. --check reads files only.
Use --unhinged for ten fixed-speed builds or --haste for sixteen builds
on the variable clock. Pass the same flag when reading the archive.
"""

import argparse
import csv
from hashlib import sha256
from math import hypot, isclose, isfinite
from pathlib import Path
from statistics import mean, median
from tempfile import TemporaryDirectory
from typing import NamedTuple

from measure_fury_slayer_horizon import BLADE_OMIT, HASTE, PROFILES, ids
from measure_fury_storm_horizon import read, require
from measure_fury_storm_wounds import following_seed
from measure_hybrid_scaling import PARAMS, measure

CONTROLS = tuple(map(str, (*BLADE_OMIT, 117406)))
UNHINGED_CONTROLS = (*CONTROLS, "136074", "123770")
HASTE_CONTROLS = (*UNHINGED_CONTROLS, *map(str, HASTE), ",".join(map(str, HASTE)))
SEEDS = (511307, 616393, 717427, 818471, 919511)
REFERENCE_SEED = 1309331
SCREEN, VERIFY, REFERENCE = 512, 4096, 32768
HASTE_REFERENCE = 16384
FIELDS = (
    "omit entries seed count dps se gain_pct gain_se_pp paired_dps rank contender reap_dps"
).split()
HEADER = ("\t".join(FIELDS) + "\n").encode()
EXTRA = "unhinged_dps unhinged_bt unhinged_bb unhinged_crits unhinged_rage".split()
UNHINGED_HEADER = ("\t".join(FIELDS + EXTRA) + "\n").encode()
PREFIX = b"profile\ttrial\tstage\t"
META = ["profile", "trial", "seed", "workers", *PARAMS, "sha256"]


class Trial(NamedTuple):
    profile: str
    trial: str
    seed: int
    workers: int

    def stages(self, matched):
        if matched:
            return ("full",)
        return ("reference",) if self.trial == "reference" else ("screen", "verify")


def schedule(matched=False, haste=False):
    # following_seed advances only the high word. Different low words
    # keep the distinct trials and the all-build reference disjoint.
    require(
        len({s % 2**32 for s in (*SEEDS, REFERENCE_SEED)}) == len(SEEDS) + 1, "seeds"
    )
    for i, seed in enumerate(SEEDS[:3] if haste else SEEDS, 1):
        if matched:
            seed = following_seed(seed, SCREEN)
        for profile in PROFILES:
            yield Trial(profile, str(i), seed, 4)
    if matched:
        return
    for profile in PROFILES:
        yield Trial(profile, "serial", SEEDS[0], 1)
    for profile in PROFILES:
        yield Trial(profile, "reference", REFERENCE_SEED, 4)


def check_unhinged(x, label, tag):
    # Counts and rage are means over 120 s. Either Bladestorm or Unhinged
    # being absent must silence just the extra strikes and their rewards.
    dps, bt, bb, crits, rage = (x[k] for k in EXTRA)
    if label in ("112284,117383", "136074"):
        require(dps == bt == bb == crits == rage == 0, tag)
    else:
        require(0 < dps <= x["dps"] - x["reap_dps"], tag)
        require(min(bt, bb, crits, rage) >= 0 and bt + bb > 0, tag)
        require(crits <= bt + bb + 1e-8, tag)


def standings(data, labels, seed, count, top, key, unhinged=False, haste=False):
    reader = csv.DictReader(data.decode().splitlines(), delimiter="\t")
    fields = FIELDS + EXTRA if unhinged or haste else FIELDS
    require(reader.fieldnames == fields, key)
    rows = {}
    for row, label in zip(reader, labels, strict=True):
        tag = key, label
        entries = (75 if haste else 70 if unhinged else 68) - (
            len(ids(label)) if label != "0" else 0
        )
        require(None not in row and None not in row.values(), tag)
        require(
            tuple(row.values())[:4] == (label, str(entries), str(seed), str(count)), tag
        )
        x = {k: float(row[k]) for k in fields[4:]}
        require(all(isfinite(v) for v in x.values()), tag)
        require(x["dps"] > 0 and x["se"] >= 0 and x["gain_se_pp"] >= 0, tag)
        require(0 <= x["reap_dps"] <= x["dps"], tag)
        require((x["reap_dps"] == 0) == (label in ("117406", "117385")), tag)
        if unhinged or haste:
            check_unhinged(x, label, tag)
        if label == "0":
            require(x["gain_pct"] == x["gain_se_pp"] == 0, tag)
        rows[label] = x
        base = rows["0"]
        ratio = x["dps"] / base["dps"]
        require(isclose(100 * (ratio - 1), x["gain_pct"], abs_tol=1e-8), tag)
        require(isclose(x["dps"], x["paired_dps"], rel_tol=1e-12), tag)
        # A paired delta-method SE must respect both marginal SEs.
        a = 100 * x["se"] / base["dps"]
        b = 100 * ratio * base["se"] / base["dps"]
        require(abs(a - b) - 1e-8 <= x["gain_se_pp"] <= a + b + 1e-8, tag)
    ordered = sorted(rows, key=lambda k: -rows[k]["gain_pct"])
    cutoff = sorted(x["gain_pct"] - 2 * x["gain_se_pp"] for x in rows.values())[-top]
    for rank, label in enumerate(ordered, 1):
        x = rows[label]
        contender = x["gain_pct"] + 2 * x["gain_se_pp"] >= cutoff
        require(x["rank"] == rank and x["contender"] == int(contender), (key, label))
    return rows


def validate(c, payload, matched=False, unhinged=False, haste=False):
    controls = HASTE_CONTROLS if haste else UNHINGED_CONTROLS if unhinged else CONTROLS
    if matched:
        return standings(payload[0], controls, c.seed, VERIFY, 1, c, unhinged, haste)
    if c.trial == "reference":
        return standings(
            payload[0],
            controls,
            c.seed,
            HASTE_REFERENCE if haste else REFERENCE,
            1,
            c,
            unhinged,
            haste,
        )
    screen = standings(
        payload[0], controls, c.seed, SCREEN, 5, (c, "screen"), unhinged, haste
    )
    # Include the equipped base for matched gains even if it missed the cut.
    selected = [k for k in controls if k == "0" or screen[k]["contender"]]
    verify = standings(
        payload[1],
        selected,
        following_seed(c.seed, SCREEN),
        VERIFY,
        1,
        (c, "verify"),
        unhinged,
        haste,
    )
    return screen, verify


def paths(folder, matched):
    prefix = "full-" if matched else ""
    return folder / f"{prefix}forecasts.tsv", folder / f"{prefix}measurements.csv"


def run(binary, folder, matched=False, unhinged=False, haste=False, distributed=False):
    binary = binary.resolve(strict=True)
    folder = folder.resolve()
    if matched:
        load(folder, unhinged=unhinged, haste=haste)
    else:
        folder.mkdir(parents=True, exist_ok=False)
    results, timings = paths(folder, matched)
    with results.open("xb") as forecasts, timings.open("x", newline="") as times:
        header = UNHINGED_HEADER if unhinged or haste else HEADER
        forecasts.write(PREFIX + header)
        writer = csv.writer(times, lineterminator="\n")
        writer.writerow(META)
        for c in schedule(matched, haste):
            stages = c.stages(matched)
            with TemporaryDirectory(dir=folder) as tmp:
                dest = Path(tmp) / "results"
                cmd = [binary, c.profile, str(c.seed), str(c.workers), dest]
                if len(stages) == 1:
                    cmd.append(stages[0])
                if haste:
                    cmd.append("haste")
                    if distributed:
                        cmd.append("distributed")
                elif unhinged:
                    cmd.append("unhinged")
                stdout, perf = measure(cmd)
                files = [dest / f"{stage}.tsv" for stage in stages]
                require(not stdout and set(dest.iterdir()) == set(files), c)
                payload = [path.read_bytes() for path in files]
            validate(c, payload, matched, unhinged, haste)
            for stage, data in zip(stages, payload, strict=True):
                require(data.startswith(header) and data.endswith(b"\n"), c)
                prefix = f"{c.profile}\t{c.trial}\t{stage}\t".encode()
                for line in data.splitlines(keepends=True)[1:]:
                    forecasts.write(prefix + line)
            digest = sha256(b"".join(payload)).hexdigest()
            writer.writerow([*c, *(perf[k] for k in PARAMS), digest])
            forecasts.flush()
            times.flush()
            print(*c, perf["wall_s"], flush=True)


def summarize(profile, trials, ref, costs, haste=False):
    winner = min(ref, key=lambda k: ref[k]["rank"])
    possible = {k for k, x in ref.items() if x["contender"]}
    print(profile, "reference order", sorted(ref, key=lambda k: ref[k]["rank"]))
    print(profile, "reference winner", winner, "2 SE contenders", sorted(possible))
    if "unhinged_dps" in ref["0"]:
        print(profile, "reference base", {k: ref["0"][k] for k in EXTRA})
    for series, times in costs.items():
        wall, cpu, rss = zip(*times)
        print(
            profile,
            series,
            "median wall s",
            median(wall),
            "CPU s",
            median(cpu),
            "peak MiB",
            max(rss) / 1024,
        )
    print(
        profile,
        "first seed 1/4 worker wall ratio",
        costs["serial"][0][0] / costs["parallel"][0][0],
    )
    sizes = [len(v) for _, v in trials]
    print(
        profile,
        "confirmed counts",
        sizes,
        "mean candidate groups",
        SCREEN * len(ref) + VERIFY * mean(sizes),
        "all candidates at confirmation budget",
        VERIFY * len(ref),
        "reference groups",
        (HASTE_REFERENCE if haste else REFERENCE) * len(ref),
    )
    for index, stage in enumerate(("screen", "verify")):
        dps, gains, errors = [], [], []
        for trial in trials:
            for k, x in trial[index].items():
                dps.append(abs(100 * (x["dps"] / ref[k]["dps"] - 1)))
                if k != "0":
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
    for screen, verify in trials:
        pick = min(verify, key=lambda k: verify[k]["rank"])
        print(
            profile,
            "screen rank of reference winner",
            int(screen[winner]["rank"]),
            "verified winner",
            pick,
            "reference gain loss pp",
            ref[winner]["gain_pct"] - ref[pick]["gain_pct"],
            "final 2 SE contenders",
            [k for k, x in verify.items() if x["contender"]],
        )
        hits.append(
            (
                screen[winner]["rank"] <= 5,
                winner in verify,
                winner == pick,
                pick in possible,
                winner in verify and bool(verify[winner]["contender"]),
            )
        )
    counts = tuple(map(sum, zip(*hits)))
    print(
        profile,
        "reference winner in top 5 / verified / first / pick in reference band / "
        "reference winner in final band",
        counts,
        "of",
        len(trials),
    )
    return counts


def load(folder, matched=False, unhinged=False, haste=False):
    forecasts, timings = paths(folder, matched)
    header = UNHINGED_HEADER if unhinged or haste else HEADER
    blocks = {}
    with forecasts.open("rb") as stream:
        require(stream.readline() == PREFIX + header, "forecast header")
        for line in stream:
            profile, trial, stage, row = line.split(b"\t", 3)
            key = (profile.decode(), trial.decode(), stage.decode())
            blocks.setdefault(key, bytearray(header)).extend(row)
    expected = [
        (c.profile, c.trial, stage)
        for c in schedule(matched, haste)
        for stage in c.stages(matched)
    ]
    require(list(blocks) == expected, "stage coverage")
    times = read(timings, META)
    results, hashes = {}, {}
    costs = {p: {"parallel": [], "serial": [], "reference": []} for p in PROFILES}
    for c, timing in zip(schedule(matched, haste), times, strict=True):
        require(tuple(timing.values())[:4] == tuple(map(str, c)), c)
        wall, user, system, rss = (float(timing[k]) for k in PARAMS)
        require(
            all(isfinite(v) and v >= 0 for v in (wall, user, system, rss))
            and min(wall, user + system, rss) > 0,
            c,
        )
        series = "parallel" if c.trial.isdigit() else c.trial
        costs[c.profile][series].append((wall, user + system, rss))
        payload = [blocks[c.profile, c.trial, stage] for stage in c.stages(matched)]
        digest = sha256(b"".join(payload)).hexdigest()
        require(digest == timing["sha256"], c)
        require(
            hashes.setdefault((c.profile, c.seed), digest) == digest, ("workers", c)
        )
        results[c.profile, c.trial] = validate(c, payload, matched, unhinged, haste)
    return results, costs


def compare_full(folder, results, costs, unhinged=False, haste=False):
    full, times = load(folder, matched=True, unhinged=unhinged, haste=haste)
    for profile in PROFILES:
        wins = 0
        for i in range(1, len(costs[profile]["parallel"]) + 1):
            key = profile, str(i)
            _, verify = results[key]
            all_rows = full[key]
            for label, x in verify.items():
                for field, value in x.items():
                    if field not in ("rank", "contender"):
                        require(value == all_rows[label][field], (key, label, field))
            winner = min(all_rows, key=lambda k: all_rows[k]["rank"])
            pick = min(verify, key=lambda k: verify[k]["rank"])
            wins += winner == pick
            if winner != pick:
                print(*key, "matched full winner", winner, "verified pick", pick)
        print(
            profile,
            "matched full winner agreements",
            wins,
            "of",
            len(costs[profile]["parallel"]),
        )
        for j, metric in enumerate(("wall", "CPU")):
            a = [t[j] for t in times[profile]["parallel"]]
            b = [t[j] for t in costs[profile]["parallel"]]
            print(
                profile,
                metric,
                "median full / screen+verify s",
                median(a),
                median(b),
                "median paired ratio",
                median(x / y for x, y in zip(a, b, strict=True)),
            )


def check(folder, unhinged=False, haste=False):
    results, costs = load(folder, unhinged=unhinged, haste=haste)
    total = []
    for profile in PROFILES:
        trials = [
            results[profile, str(i)]
            for i in range(1, len(costs[profile]["parallel"]) + 1)
        ]
        total.append(
            summarize(
                profile, trials, results[profile, "reference"], costs[profile], haste
            )
        )
    print(
        "Combined counts",
        tuple(map(sum, zip(*total))),
        "of",
        sum(len(v["parallel"]) for v in costs.values()),
    )
    print(
        "Trials share one reference per profile. The 2 SE bands describe sampling uncertainty only."
    )
    if any(path.exists() for path in paths(folder, True)):
        compare_full(folder, results, costs, unhinged, haste)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--run", type=Path, nargs=2, metavar=("BINARY", "NEW_DIR"))
    mode.add_argument("--match", type=Path, nargs=2, metavar=("BINARY", "EXISTING_DIR"))
    mode.add_argument("--check", type=Path, metavar="DIR")
    series = parser.add_mutually_exclusive_group()
    series.add_argument(
        "--haste",
        action="store_true",
        help="use the 75-entry profile and 15 controls on the variable clock",
    )
    series.add_argument(
        "--unhinged",
        action="store_true",
        help="use ten builds with Unhinged and Opportunist",
    )
    series.add_argument(
        "--distributed",
        action="store_true",
        help="use all 75 entries and the Bladestorm retry distribution",
    )
    args = parser.parse_args()
    args.haste |= args.distributed
    if args.run:
        run(
            *args.run,
            unhinged=args.unhinged,
            haste=args.haste,
            distributed=args.distributed,
        )
    if args.match:
        run(
            *args.match,
            matched=True,
            unhinged=args.unhinged,
            haste=args.haste,
            distributed=args.distributed,
        )
    check(
        args.check or (args.run or args.match)[1],
        unhinged=args.unhinged,
        haste=args.haste,
    )
