"""Cold Slayer measurements on the local Rust example. --check reads files only."""

import argparse
import csv
import os
from hashlib import sha256
from math import hypot, isclose, isfinite
from pathlib import Path
from statistics import mean, median
from typing import NamedTuple

from measure_fury_storm_horizon import read, require
from measure_fury_storm_wounds import following_seed
from measure_hybrid_scaling import PARAMS, measure

PROFILES = ("MID1", "MID2")
OMIT = (0, 117385, 134032, 136735, 112271, 137472)
BLADE_OMIT = (0, "112284,117383", 117383, 117385, 117417, 117407, "112198,118850")
BLADE_REQUIRED = {112198, 112284, 117383, 117385, 117407, 117417, 118850}
BLADE_EXCLUDED = {112224, 112267, 112275, 117406, 123770, 136074, 136076, 136449}
HASTE = (112224, 112267, 112275, 136076, 136449)
HASTE_US = 4_000_000
SHORT_US, LONG_US = 6_000_000, 120_000_000
CAP, SHORT, FAST, REFERENCE = 150_000, 32_768, 4096, 32_768
SEED, REPEATS, WORKERS = 1, 3, 4
FIELDS = (
    "profile mode duration_us budget seed off_hand_us omit entries included omitted "
    "omnium status dps se gain_pct gain_se_pp slayer_dps executioner_bonus_dps "
    "slayer_hits demise_grants odyn_dps wounds_dps bloodbath_dot_dps reck_seconds "
    "reck_casts execute_casts rampage_casts odyn_casts final_interval_damage decisions "
    "gushing_dps rend_dps gushing_applications rend_applications work"
).split()
BLADE_FIELDS = (
    FIELDS[:-1]
    + (
        "bladestorm_dps bladestorm_casts bladestorm_ticks bladestorm_rage bolt_dps "
        "bolt_casts locked_seconds demise_stacks_spent overwhelmed_seconds blade_cdr_seconds work"
    ).split()
)
CONTACT_FIELDS = (
    BLADE_FIELDS[:-1]
    + "unhinged_dps unhinged_bt unhinged_bb unhinged_crits unhinged_rage work".split()
)
CONTACTS = {117406, 123770, 136074}
META = ["file", "repeat", "workers", *PARAMS, "sha256"]


class Case(NamedTuple):
    profile: str
    series: str
    mode: str
    duration_us: int
    budget: int
    seed: int
    workers: int = WORKERS
    repeat: int = 1

    @property
    def file(self):
        return f"{self.profile}-{self.series}.tsv"

    @property
    def args(self):
        return self.profile, self.mode, self.duration_us, self.budget, self.seed


def cases(unhinged=False, haste=False, distributed=False):
    if unhinged or haste:
        duration = HASTE_US if haste else SHORT_US
        short_cap = 400_000 if distributed else CAP
        # Long rankings are measured separately with fury_slayer_verify.
        for p in PROFILES:
            for i in range(1, REPEATS + 1):
                yield Case(p, "exact", "exact", duration, short_cap, 0, repeat=i)
                yield Case(p, "short", "fixed", duration, SHORT, 48017, repeat=i)
            yield Case(p, "cap", "exact", LONG_US, CAP, 0)
        return
    # Reserve distinct blocks of the Rust stream for each sampled series.
    require(SHORT + FAST + REFERENCE <= 1 << 32 and REFERENCE > FAST, "budgets")
    fast = following_seed(SEED, SHORT)
    reference = following_seed(fast, FAST)
    for p in PROFILES:
        yield Case(p, "exact", "exact", SHORT_US, CAP, 0)
        yield Case(p, "short", "fixed", SHORT_US, SHORT, SEED)
        yield Case(p, "cap", "exact", LONG_US, CAP, 0)
        for i in range(REPEATS):
            for workers in ((WORKERS, 1) if i % 2 else (1, WORKERS)):
                yield Case(p, "fast", "charge", LONG_US, FAST, fast, workers, i + 1)
        yield Case(p, "reference", "charge", LONG_US, REFERENCE, reference)


def archive(data):
    # Quote a final empty TSV field so whitespace trimming in editors
    # cannot remove the delimiters for unavailable metrics at the cap.
    return data.replace(b"\t\n", b'\t""\n')


def run(binary, folder, blade=False, unhinged=False, haste=False, distributed=False):
    binary = binary.resolve(strict=True)
    folder.mkdir(parents=True, exist_ok=False)
    frozen = {}
    with (folder / "measurements.csv").open("x", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(META)
        for c in cases(unhinged, haste, distributed):
            command = [binary, *map(str, (*c.args, c.workers))]
            if haste:
                command.append("haste")
                if distributed:
                    command.append("distributed")
            elif unhinged:
                command.append("unhinged")
            elif blade:
                command.append("blade")
            data, perf = measure(command)
            data = archive(data)
            if c.file in frozen:
                require(frozen[c.file] == data, ("worker or repeat disagreement", c))
            else:
                frozen[c.file] = data
                (folder / c.file).write_bytes(data)
            writer.writerow(
                [
                    c.file,
                    c.repeat,
                    c.workers,
                    *(perf[k] for k in PARAMS),
                    sha256(data).hexdigest(),
                ]
            )
            stream.flush()
            print(c.file, c.repeat, c.workers, perf["wall_s"], flush=True)


def ids(text):
    values = list(map(int, text.split(","))) if text else []
    require(values == sorted(set(values)) and all(i > 0 for i in values), text)
    return set(values)


def blade_metrics(c, x, omit, haste=False):
    label = c.file, omit
    tol = 1e-8
    seconds = c.duration_us / 1e6
    casts, ticks = x["bladestorm_casts"], x["bladestorm_ticks"]
    spent, bolts = x["demise_stacks_spent"], x["bolt_casts"]
    require(max(x["locked_seconds"], x["overwhelmed_seconds"]) <= seconds + tol, label)
    # Each cast has an immediate pair and four more intervals, plus up to
    # three from Demise. A horizon can truncate the last cast or projectile.
    require(spent <= 3 * casts + tol, label)
    require(casts <= ticks + tol, label)
    if not haste:
        require(ticks <= 5 * casts + spent + tol, label)
    require(bolts <= casts + tol, label)
    require(x["blade_cdr_seconds"] <= 25 * x["execute_casts"] + tol, label)
    if omit == "112284,117383":
        require(casts == ticks == spent == x["locked_seconds"] == 0, label)
    elif c.mode == "charge":
        require(casts > 0 and x["locked_seconds"] > 0, label)
    if omit == 117385:
        require(spent == 0, label)
    if omit == 117417:
        require(x["blade_cdr_seconds"] == 0, label)
    if omit in ("112284,117383", 117417, "112198,118850"):
        require(bolts == 0, label)
    elif c.mode == "charge":
        require(bolts > 0 and x["bolt_dps"] > 0, label)
    if bolts == 0:
        require(x["bolt_dps"] == 0, label)
    if ticks == 0:
        require(x["bladestorm_dps"] == x["bladestorm_rage"] == 0, label)
    else:
        require(x["bladestorm_dps"] > 0 and x["bladestorm_rage"] > 0, label)
        require(5 * ticks - tol <= x["bladestorm_rage"] <= 7.5 * ticks + tol, label)


def metrics(c, row, omit, base, blade=False, unhinged=False, haste=False):
    label = c.file, omit
    fields = CONTACT_FIELDS if unhinged else BLADE_FIELDS if blade else FIELDS
    x = {k: float(row[k]) for k in fields[12:]}
    for k, v in x.items():
        require(isfinite(v) and (v >= 0 or k == "gain_pct"), (label, k))
    seconds = c.duration_us / 1e6
    dps, work, tol = x["dps"], int(row["work"]), 1e-8
    require(dps > 0 and work > 0, label)
    parts = (
        "slayer_dps",
        "executioner_bonus_dps",
        "odyn_dps",
        "wounds_dps",
        "bloodbath_dot_dps",
        "gushing_dps",
        "rend_dps",
    )
    if blade:
        blade_metrics(c, x, omit, haste)
        if omit == 117383:
            # At one target Culling Cyclone changes only the spin component.
            delta = 0.2 * x["bladestorm_dps"]
            require(isclose(base["bladestorm_dps"], 6 * delta), label)
            require(isclose(base["dps"] - dps, delta), label)
            changed = {
                "dps",
                "se",
                "gain_pct",
                "gain_se_pp",
                "final_interval_damage",
                "bladestorm_dps",
            }
            for k in x.keys() - changed:
                require(isclose(base[k], x[k], abs_tol=tol), (label, k))
        parts += ("bladestorm_dps", "bolt_dps")
    if haste:
        # A speed change inside Bladestorm may alter the number of pairs.
        # The instant pair is even. Each cast can end with at most one
        # more even than odd contact, also when the horizon clips a cast.
        odd = x["unhinged_bb"] + x["unhinged_bt"]
        unmatched = x["bladestorm_ticks"] - 2 * odd
        require(-tol <= unmatched <= x["bladestorm_casts"] + tol, label)
        require(0 < odd and x["unhinged_crits"] <= odd + tol, label)
        require(x["unhinged_dps"] > 0 and x["unhinged_rage"] > 0, label)
        require(x["unhinged_crits"] <= x["gushing_applications"] + tol, label)
        parts += ("unhinged_dps",)
    elif unhinged:
        # Both extra hits on this specific six-second opening land
        # under Reckless Abandon. No other blood attack occurs.
        require(isclose(x["unhinged_bb"], 2.0) and x["unhinged_bt"] == 0, label)
        require(0 < x["unhinged_crits"] <= 2 and x["unhinged_rage"] > 0, label)
        require(isclose(x["unhinged_crits"], x["gushing_applications"]), label)
        require(x["unhinged_dps"] > 0 and isclose(x["bladestorm_ticks"], 5.0), label)
        parts += ("unhinged_dps",)
    require(sum(x[k] for k in parts) <= dps * (1 + tol), label)
    require(x["final_interval_damage"] <= seconds * dps * (1 + tol), label)
    require(
        0 < x["reck_seconds"] <= seconds + tol and x["reck_casts"] >= 1 - tol, label
    )
    casts = x["execute_casts"] + x["rampage_casts"] + x["odyn_casts"]
    if blade:
        casts += x["bladestorm_casts"] + x["bolt_casts"]
    # Each Gushing Wound comes from Bloodthirst/Bloodbath and each Rend
    # from Whirlwind. Neither overlaps the counted casts above on this list.
    applications = x["gushing_applications"] + x["rend_applications"]
    if unhinged or haste:
        applications -= x["unhinged_crits"]
    foreground = x["slayer_hits"] - x.get("unhinged_bt", 0.0)
    require(x["decisions"] + tol >= max(1, casts + applications, foreground), label)
    require(x["demise_grants"] <= x["slayer_hits"] + tol, label)
    if omit == 117385:
        require(x["demise_grants"] == 0, label)
    elif c.mode == "exact":
        # Only the full law averages the same stack history as the grants.
        # Conditional means on sampled paths need not leave 0..2 stacks.
        require(-tol <= x["slayer_hits"] - 3 * x["demise_grants"] <= 2 + tol, label)
    if omit == 136735:
        require(x["odyn_casts"] == x["odyn_dps"] == 0, label)
    if omit == 112271:
        require(x["gushing_applications"] == x["gushing_dps"] == 0, label)
    if omit == 137472:
        require(x["rend_applications"] == x["rend_dps"] == 0, label)
    if c.mode == "exact":
        require(x["se"] == 0 and work <= c.budget, label)
    else:
        require(isclose(x["decisions"] * c.budget, work), label)
    if not omit:
        require(x["gain_pct"] == x["gain_se_pp"] == 0, label)
    else:
        ratio = dps / base["dps"]
        require(isclose(x["gain_pct"], 100 * (ratio - 1), abs_tol=tol), label)
        # A paired delta-method SE must respect the two marginal SEs
        # even though their covariance is not included in the TSV.
        a = 100 * x["se"] / base["dps"]
        b = 100 * ratio * base["se"] / base["dps"]
        require(abs(a - b) - tol <= x["gain_se_pp"] <= a + b + tol, label)
    return x


def validate(c, data, builds, blade=False, unhinged=False, haste=False):
    unhinged = unhinged or haste
    blade = blade or unhinged
    fields = CONTACT_FIELDS if unhinged else BLADE_FIELDS if blade else FIELDS
    controls = BLADE_OMIT if blade else OMIT
    reader = csv.DictReader(data.decode().splitlines(), delimiter="\t")
    require(reader.fieldnames == fields, c.file)
    rows = {}
    delay = "" if c.mode == "charge" else 50_000
    for row, omit in zip(reader, controls if c.mode == "charge" else (0,), strict=True):
        label = c.file, omit
        require(None not in row and None not in row.values(), label)
        removed = ids(str(omit)) if omit else set()
        expected = (
            *c.args,
            delay,
            omit,
            (75 if haste else 70 if unhinged else 67 if blade else 63) - len(removed),
        )
        require(tuple(row.values())[:8] == tuple(map(str, expected)), label)
        active, excluded, runes = (ids(row[k]) for k in fields[8:11])
        require(
            len(active) == int(row["entries"]) and len(active | excluded) == 75, label
        )
        require(not (active & excluded or (active | excluded) & runes), label)
        require(len(runes) == (5 if c.profile == "MID2" else 0), label)
        require(removed <= excluded, label)
        active.update(removed)
        excluded.difference_update(removed)
        if blade:
            extra = CONTACTS | set(HASTE) if haste else CONTACTS if unhinged else set()
            require(
                BLADE_REQUIRED | extra <= active and excluded == BLADE_EXCLUDED - extra,
                label,
            )
        build = active, excluded, runes
        require(builds.setdefault(c.profile, build) == build, label)
        if c.series == "cap":
            require(
                row["status"] == "TooManyStates"
                and not any(row[k] for k in fields[12:]),
                label,
            )
        else:
            require(row["status"] == "ok", label)
            rows[omit] = metrics(c, row, omit, rows.get(0), blade, unhinged, haste)
    return rows


def summarize(results, costs, haste=False):
    walls = {}
    for key, times in costs.items():
        wall, cpu, rss = zip(*times)
        walls[key] = median(wall)
        print(
            *key,
            "runs",
            len(times),
            "median wall s",
            median(wall),
            "median cpu s",
            median(cpu),
            "peak MiB",
            max(rss) / 1024,
        )
    short_errors = []
    for p in PROFILES:
        exact, short = (results[p, s][0] for s in ("exact", "short"))
        difference = abs(short["dps"] - exact["dps"])
        if short["se"]:
            z = difference / short["se"]
        else:
            z = 0.0 if difference == 0 else float("inf")
        short_errors.append(z)
        print(
            p,
            "short exact/sample DPS",
            exact["dps"],
            short["dps"],
            "SE units",
            z,
            "long exact TooManyStates",
            CAP,
        )
        if (p, "fast") not in results:
            require(z <= 4, p)
            if not haste:
                require(isclose(exact["unhinged_dps"], short["unhinged_dps"]), p)
            continue
        fast, ref = (results[p, s] for s in ("fast", "reference"))
        print(
            p,
            "fast speedup",
            walls[p, "fast", 1] / walls[p, "fast", WORKERS],
            "base fast/reference DPS",
            fast[0]["dps"],
            ref[0]["dps"],
        )
        fast_order = sorted(fast, key=lambda i: -fast[i]["gain_pct"])
        ref_order = sorted(ref, key=lambda i: -ref[i]["gain_pct"])
        print(p, "fast/reference order by omitted entry", fast_order, ref_order)
        errors = []
        for omit in fast:
            if not omit:
                continue
            a, b = fast[omit], ref[omit]
            errors.append(abs(a["gain_pct"] - b["gain_pct"]))
            print(
                p,
                omit,
                "fast/reference gain %",
                a["gain_pct"],
                b["gain_pct"],
                "difference SE pp",
                hypot(a["gain_se_pp"], b["gain_se_pp"]),
            )
        print(p, "mean/max absolute gain difference pp", mean(errors), max(errors))
    print("Maximum short disagreement in SE units", max(short_errors))


def check(folder, blade=False, unhinged=False, haste=False, distributed=False):
    blade = blade or unhinged or haste
    schedule = list(cases(unhinged, haste, distributed))
    require(
        {p.name for p in folder.glob("*.tsv")} == {c.file for c in schedule}, "coverage"
    )
    builds, results, costs = {}, {}, {}
    records = read(folder / "measurements.csv", META)
    for c, timing in zip(schedule, records, strict=True):
        require(
            tuple(timing.values())[:3] == (c.file, str(c.repeat), str(c.workers)), c
        )
        wall, user, system, rss = (float(timing[k]) for k in PARAMS)
        require(
            all(isfinite(v) and v >= 0 for v in (wall, user, system, rss))
            and min(wall, user + system, rss) > 0,
            c,
        )
        costs.setdefault((c.profile, c.series, c.workers), []).append(
            (wall, user + system, rss)
        )
        data = (folder / c.file).read_bytes()
        require(sha256(data).hexdigest() == timing["sha256"], c)
        key = c.profile, c.series
        if key not in results:
            results[key] = validate(c, data, builds, blade, unhinged, haste)
    if blade:
        # Both supplied MID inputs encode the same talents, but differ in
        # gear and Omnium runes. Compare the restored base after every omission.
        require(builds["MID1"][:2] == builds["MID2"][:2], "MID talent selections")
    print(len(records), "processes verified")
    summarize(results, costs, haste)
    return results, costs


def compare(separate, shared, blade=False):
    a, prior = check(separate, blade)
    b, current = check(shared, blade)
    count = 0
    for key, rows in a.items():
        for omit, row in rows.items():
            for field, value in row.items():
                other = b[key][omit][field]
                require(
                    isclose(value, other, rel_tol=1e-10, abs_tol=1e-10),
                    (key, omit, field, value, other),
                )
            count += 1
    print(count, "paired forecasts verified")
    for profile in PROFILES:
        for workers in (1, WORKERS):
            key = profile, "fast", workers
            for j, label in enumerate(("wall", "CPU")):
                before = median(x[j] for x in prior[key])
                after = median(x[j] for x in current[key])
                print(
                    profile,
                    workers,
                    label,
                    "separate/shared",
                    before,
                    after,
                    "ratio",
                    before / after,
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--run", type=Path, metavar="NEW_DIR")
    action.add_argument("--check", type=Path, metavar="DIR")
    action.add_argument("--compare", nargs=2, type=Path, metavar=("SEPARATE", "SHARED"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--haste",
        action="store_true",
        help="compare the 75-entry variable clock to exact propagation and test the long cap",
    )
    mode.add_argument(
        "--unhinged",
        action="store_true",
        help="compare six-second 70-entry forecasts and test the long exact cap",
    )
    mode.add_argument(
        "--blade", action="store_true", help="use the 67-entry MID Bladestorm controls"
    )
    target = Path(
        os.environ.get("CARGO_TARGET_DIR", Path(__file__).with_name("target"))
    )
    parser.add_argument(
        "--binary", type=Path, default=target / "release/examples/fury_slayer_horizon"
    )
    mode.add_argument(
        "--distributed",
        action="store_true",
        help="use 75 entries and the retry distribution, with a larger 4 s state cap",
    )
    args = parser.parse_args()
    args.haste |= args.distributed
    if args.run:
        run(
            args.binary,
            args.run,
            args.blade,
            args.unhinged,
            args.haste,
            args.distributed,
        )
    if args.compare:
        if args.unhinged or args.haste:
            parser.error("--compare expects long charge series")
        compare(*args.compare, blade=args.blade)
    else:
        check(
            args.run or args.check,
            args.blade,
            args.unhinged,
            args.haste,
            args.distributed,
        )
