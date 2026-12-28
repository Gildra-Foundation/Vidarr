"""Audit cold 120-second Rust trials. MID blade compares seven candidates."""

import argparse
import csv
from hashlib import sha256
from io import StringIO
from math import ceil, isclose, isfinite
from pathlib import Path
from statistics import median, mean

from measure_hybrid_scaling import measure, PARAMS
from measure_fury_storm_horizon import read, require
from measure_fury_storm_wounds import following_seed

FIELDS = "omit,bins,mode,seed,groups,confirmation_seed,count,dps,se,reference_dps,gain_pct,gain_se_pp,pilot_se_pp,work,paired_dps,rank,contender"
META = ["series", "repeat", "workers", *PARAMS, "sha256"]
OMIT = (0, 136735, 112279, 112268, 136069, 117404)
TARGET = {"adaptive": 0.08, "buffered": 0.065, "checked": 0.065}


def reference_case(mid):
    from measure_fury_slayer_horizon import cases

    return next(c for c in cases() if c.profile == mid and c.series == "reference")


def schedule(charge, mid=None, blade=False):
    require(not blade or (charge and mid in ("MID1", "MID2")), "blade needs MID")
    bins = 1 if charge else 24
    # A rotation of the execution order, with a different seed per repeat.
    for i, seed in enumerate((511307, 616393, 717427, 818471, 919511)):
        modes = ["fast", "adaptive", "buffered", "fixed"]
        if blade:
            modes = ["fast", "checked"]
        elif charge:
            modes.append("checked")
        for name in modes[i % len(modes) :] + modes[: i % len(modes)]:
            n = {"fast": 512, "fixed": 4096}.get(name, 128)
            yield name, i, 4, bins, seed, n, name if name in TARGET else "fixed"
    if blade:
        # Check thread invariance on the actual adaptive ranking. Reuse
        # the frozen reference only after all predictions have been saved.
        yield "serial", 0, 1, bins, 511307, 128, "checked"
        return
    yield "serial", 0, 1, bins, 511307, 128, "buffered"
    if mid:
        # Reproduce the frozen large-sample control after all predictions.
        control = reference_case(mid)
        yield "independent", 0, 4, 1, control.seed, control.budget, "fixed"
    else:
        yield "independent", 0, 4, 1 if charge else 48, 350017, 16384, "fixed"


def paths(folder, mid, blade=False):
    prefix = f"{mid}-" if mid else ""
    if blade:
        prefix += "blade-"
    return folder / f"{prefix}precision.csv", folder / f"{prefix}precision-times.csv"


def controls(mid, blade):
    if mid:
        from measure_fury_slayer_horizon import BLADE_OMIT, OMIT as MID_OMIT

        return BLADE_OMIT if blade else MID_OMIT
    return OMIT


def run(binary, folder, charge, mid=None, blade=False):
    results, timings = paths(folder, mid, blade)
    size = len(controls(mid, blade))
    with results.open("x") as rows, timings.open("x") as times:
        writer = csv.writer(times, lineterminator="\n")
        writer.writerow(META)
        print("series,repeat," + FIELDS, file=rows)
        for name, i, w, bins, seed, n, mode in schedule(charge, mid, blade):
            cmd = [binary.resolve(), *map(str, (bins, w, seed, n, mode))]
            if charge:
                cmd.append(mid or "charge")
            if blade:
                cmd.append("blade")
            data, perf = measure(cmd)
            header, *lines = data.decode().splitlines()
            require(header == FIELDS and len(lines) == size, name)
            for line in lines:
                print(name, i, line, file=rows, sep=",")
            writer.writerow(
                [name, i, w, *(perf[k] for k in PARAMS), sha256(data).hexdigest()]
            )
            times.flush()
            rows.flush()
            print(name, i, perf["wall_s"], flush=True)


def check(folder, charge, mid=None, blade=False):
    omissions = controls(mid, blade)
    width = len(omissions)
    results, timings = paths(folder, mid, blade)
    columns = FIELDS.split(",")
    predictions = read(results, ["series", "repeat", *columns])
    costs = read(timings, META)
    require(len(predictions) == width * len(costs), "size")
    cases = {}
    prior = {
        (r["repeat"], r["omit"]): r
        for r in predictions
        if r["series"] == "buffered"
    }
    for j, (timing, params) in enumerate(
        zip(costs, schedule(charge, mid, blade), strict=True)
    ):
        name, i, w, bins, seed, n, mode = params
        rows = predictions[width * j : width * (j + 1)]
        key = (name, i)
        require(tuple(timing.values())[:3] == (name, str(i), str(w)), key)
        wall, user, system, rss = (float(timing[k]) for k in PARAMS)
        require(
            all(isfinite(v) and v >= 0 for v in (wall, user, system, rss))
            and min(wall, user + system, rss) > 0,
            key,
        )
        # Reconstruct the binary's CSV including quotes around paired IDs.
        raw = StringIO()
        writer = csv.writer(raw, lineterminator="\n")
        writer.writerow(columns)
        writer.writerows([row[k] for k in columns] for row in rows)
        require(sha256(raw.getvalue().encode()).hexdigest() == timing["sha256"], key)
        confirm = seed if mode == "fixed" else following_seed(seed, n)
        count = int(rows[0]["count"])
        if mode != "checked":
            require(count == max(int(r["count"]) for r in rows[1:]), key)
        planned = []
        for r, omit in zip(rows, omissions, strict=True):
            retry = False
            if mode == "checked" and blade:
                # The checked series does not rerun buffered. Its seed
                # identifies an independent replacement, if one was made.
                retry = bool(omit) and int(r["confirmation_seed"]) == following_seed(
                    confirm, 4096
                )
            elif mode == "checked":
                before = prior[str(i), str(omit)]
                old = int(before["count"])
                prior_se = float(before["gain_se_pp"])
                retry = prior_se > 0.08 and old < 4096
                if retry:
                    step = prior_se / TARGET[mode]
                    require(
                        int(r["count"]) == max(128, min(4096, ceil(old * step * step))),
                        key,
                    )
                    require(r["pilot_se_pp"] == before["pilot_se_pp"], key)
                else:
                    require(
                        all(r[k] == before[k] for k in columns[:14] if k != "mode"), key
                    )
            actual_seed = following_seed(confirm, 4096) if retry else confirm
            require(
                tuple(r.values())[:8]
                == tuple(map(str, (name, i, omit, bins, mode, seed, n, actual_seed))),
                key,
            )
            p = r["pilot_se_pp"]
            require((not p) == (mode == "fixed"), key)
            size = int(r["count"])
            if mode == "fixed":
                require(size == n, key)
            elif retry and not blade:
                require(isfinite(float(p)), key)
            elif omit:
                f = float(p) / TARGET[mode]
                require(isfinite(f) and f >= 0, key)
                initial = max(128, min(4096, ceil(n * f * f)))
                planned.append(initial)
                if retry:
                    # The exact discarded SE is unavailable. A failed
                    # first pass must exceed 0.08 pp to trigger a retry.
                    scale = 0.08 / TARGET[mode]
                    minimum = min(4096, ceil(initial * scale * scale))
                    require(initial < 4096 and minimum <= size <= 4096, key)
                else:
                    require(size == initial, key)
            else:
                require(float(p) == 0, key)
            dps, se, base, gain, err = (float(r[k]) for k in columns[7:12])
            require(all(isfinite(v) for v in (dps, se, base, gain, err)), key)
            require(min(dps, base, se) > 0 and err >= 0 and int(r["work"]) >= size, key)
            require(isclose(gain, 100 * (dps / base - 1), abs_tol=1e-8), key)
            if blade and mode == "checked" and not retry:
                require(err <= 0.08 or size == 4096, key)
            if size == count and not retry:
                require(base == float(rows[0]["dps"]), key)
            if not omit:
                require(gain == err == 0, key)
        if blade and mode == "checked":
            require(count == max(planned), key)
        lower = sorted(float(r["gain_pct"]) - 2 * float(r["gain_se_pp"]) for r in rows)
        order = sorted(rows, key=lambda r: -float(r["gain_pct"]))
        for rank, r in enumerate(order, 1):
            gain = float(r["gain_pct"])
            require(int(r["rank"]) == rank, key)
            require(
                isclose(
                    float(r["paired_dps"]),
                    float(rows[0]["dps"]) * (1 + gain / 100),
                    rel_tol=1e-12,
                ),
                key,
            )
            require(
                int(r["contender"])
                == int(gain + 2 * float(r["gain_se_pp"]) >= lower[-5]),
                key,
            )
        cases[key] = rows, (wall, user + system, rss / 1024), timing["sha256"]
    parallel = "checked" if blade else "buffered"
    require(cases["serial", 0][2] == cases[parallel, 0][2], "worker invariance")
    if not blade:
        ref = cases["independent", 0][0]
    if mid:
        from measure_fury_slayer_horizon import META as HORIZON_META, validate

        c = reference_case(mid)
        data = (folder / c.file).read_bytes()
        frozen = validate(c, data, {}, blade)
        if blade:
            manifest = read(folder / "measurements.csv", HORIZON_META)
            hashes = [r["sha256"] for r in manifest if r["file"] == c.file]
            require(hashes == [sha256(data).hexdigest()], c.file)
            order = sorted(frozen, key=lambda omit: -frozen[omit]["gain_pct"])
            ref = [
                dict(frozen[omit], omit=str(omit), rank=order.index(omit) + 1)
                for omit in omissions
            ]
            print(mid, "frozen reference order", order)
        else:
            for row in ref:
                expected = frozen[int(row["omit"])]
                for k in ("dps", "se", "gain_pct", "gain_se_pp", "work"):
                    require(float(row[k]) == expected[k], (mid, k))
            print(mid, "all reference forecasts match the frozen sample")
    for s in dict.fromkeys(k[0] for k in cases):
        trials = [v for (k, i), v in cases.items() if k == s]
        time, cpu, rss = zip(*(v[1] for v in trials))
        dps, gains, errors, projected = [], [], [], []
        raw_match = paired_match = extra = 0
        expected = [int(r["rank"]) for r in ref]
        winner = expected.index(1)
        wins = in_five = in_contenders = 0
        for rows, _, _ in trials:
            raw = sorted(rows, key=lambda r: -float(r["dps"]))
            raw_match += all(
                r["omit"] == next(v["omit"] for v in ref if int(v["rank"]) == j)
                for j, r in enumerate(raw, 1)
            )
            ranks = [int(r["rank"]) for r in rows]
            paired_match += ranks == expected
            wins += ranks[winner] == 1
            in_five += ranks[winner] <= 5
            in_contenders += int(rows[winner]["contender"])
            extra += sum(int(r["contender"]) for r in rows) - 5
            for j, (r, q) in enumerate(zip(rows, ref, strict=True)):
                projected.append(
                    abs(100 * (float(r["paired_dps"]) / float(q["dps"]) - 1))
                )
                dps.append(abs(100 * (float(r["dps"]) / float(q["dps"]) - 1)))
                if j:
                    gains.append(abs(float(r["gain_pct"]) - float(q["gain_pct"])))
                    errors.append(float(r["gain_se_pp"]))
        print(
            s,
            "median wall, CPU, peak RSS MiB",
            median(time),
            median(cpu),
            max(rss),
            "DPS % mean/max",
            mean(dps),
            max(dps),
            "gain pp mean/max",
            mean(gains),
            max(gains),
            "SE <=0.08 pp",
            sum(e <= 0.08 for e in errors),
            "/",
            len(errors),
            "worst",
            max(errors),
            "projected mean/max",
            mean(projected),
            max(projected),
            "full order raw/paired",
            raw_match,
            paired_match,
            "extra",
            extra,
        )
        if blade:
            print(
                s,
                "reference winner first / top 5 / contenders",
                wins,
                in_five,
                in_contenders,
                "of",
                len(trials),
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--run", type=Path, nargs=2, metavar=("BINARY", "FOLDER"))
    mode.add_argument("--check", type=Path)
    opening = parser.add_mutually_exclusive_group()
    opening.add_argument(
        "--mid",
        choices=("MID1", "MID2"),
        help="use the corresponding Slayer Charge controls and saved reference in FOLDER",
    )
    opening.add_argument(
        "--charge",
        action="store_true",
        help="use fixed swing times and the distributed opening off-hand delay",
    )
    parser.add_argument(
        "--blade",
        action="store_true",
        help="use seven MID Bladestorm controls and the saved horizon reference",
    )
    args = parser.parse_args()
    if args.blade and not args.mid:
        parser.error("--blade requires --mid MID1 or --mid MID2")
    charge = args.charge or bool(args.mid)
    if args.run:
        run(*args.run, charge, args.mid, args.blade)
    check(args.run[1] if args.run else args.check, charge, args.mid, args.blade)
