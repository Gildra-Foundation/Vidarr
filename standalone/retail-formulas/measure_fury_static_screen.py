"""Cold two-slot checks. No external simulator, no preloaded ranking."""

import argparse
import csv
from hashlib import sha256
from itertools import groupby, islice, product
from math import isclose, isfinite
from pathlib import Path
from statistics import median, mean

from extract_fury_static import FIXTURE, REALM, US, checked
from measure_hybrid_scaling import PARAMS, measure
from measure_fury_storm_horizon import require

MARKETS = {
    REALM: (
        FIXTURE,
        "562831bc9f4c21f94572df18723af7778b6ae26187a4b947010839a970c8b352",
        (148, 126, 10537, 3579),
        0,
    ),
    US: (
        FIXTURE.parent / "us-3676/market.tsv",
        "19207fe8964be8928c1086c96d7a3def276b13c3f635573006dd897d5fa49779",
        (59, 75, 1555, 465),
        1000,
    ),
}
BUDGET = 10_000_000
SEEDS = (56113, 56123, 56131)
FULL = 56333
HEADER = "job mode copper workers seed groups batch".split() + list(PARAMS) + ["sha256"]
COLUMNS = "stage rank index head_lot chest_lot price_copper priority dps se gain_pct gain_se_pp contender".split()


def jobs(realm=REALM):
    offset = MARKETS[realm][3]
    for trial in range(1, 4):
        yield (f"static{trial}", "static", 8, None, None)
    yield ("serial", "static", 1, None, None)
    for trial, seed in enumerate(SEEDS, 1):
        yield (f"pick{trial}", "pick", 8, seed + offset, 4096)
    yield ("check", "pick", 8, 56149 + offset, 16384)
    yield ("full", "full", 8, FULL + offset, 4096)


def arguments(mode, workers, seed, groups):
    return [
        mode,
        str(BUDGET),
        str(workers),
        *([str(seed), str(groups), "32"] if seed else [""] * 3),
    ]


def run(binary, folder, realm=REALM):
    fixture, digest, _, _ = MARKETS[realm]
    checked(fixture, digest)
    binary = binary.resolve(strict=True)
    folder.mkdir(parents=True)
    # This additional diagnostic freezes preselection for every cheaper
    # budget. Keep its extra I/O outside the timings of the five-row path.
    data, _ = measure([binary, "curve", fixture, str(BUDGET), "1"])
    (folder / "curve.tsv").write_bytes(data)
    with (folder / "runs.csv").open("x", newline="") as out:
        w = csv.writer(out, lineterminator="\n")
        w.writerow(HEADER)
        for job, mode, workers, seed, groups in jobs(realm):
            args = arguments(mode, workers, seed, groups)
            data, stats = measure([binary, mode, fixture, *filter(None, args[1:])])
            (folder / f"{job}.tsv").write_bytes(data)
            w.writerow(
                [job, *args, *(stats[k] for k in PARAMS), sha256(data).hexdigest()]
            )
            out.flush()
            print(job, stats["wall_s"], flush=True)


def candidates(realm):
    """Reconstruct minimum-price representatives independently from the TSV."""
    fixture, digest, coverage, _ = MARKETS[realm]
    checked(fixture, digest)
    with fixture.open() as src:
        head, chest = [], []
        for r in csv.DictReader(src, delimiter="\t"):
            stats = tuple(
                int(r[name])
                for name in "strength armor crit haste mastery versatility".split()
            )
            {"head": head, "chest": chest}[r["slot"]].append(
                (int(r["lot"]), int(r["price_copper"]), stats)
            )
    best = {}
    pairs = []
    for (h, p, a), (c, q, b) in product(head, chest):
        if p + q > BUDGET:
            continue
        key = tuple(x + y for x, y in zip(a, b, strict=True))
        cart = p + q, h, c
        best[key] = min(best.get(key, cart), cart)
        pairs.append((cart, key))
    require((len(head), len(chest), len(pairs), len(best)) == coverage, "coverage")
    carts = sorted(best.values())
    indices = {cart: i for i, cart in enumerate(carts)}
    # Retain ALL feasible pairs so a fixed purchase can use a vector
    # whose cheapest representative on the unrestricted market differs.
    return carts, [(cart, indices[best[key]]) for cart, key in pairs]


def eligible(realm=REALM):
    return candidates(realm)[0]


def fixed_purchases(pairs, slot, priority, full):
    """Post-hoc sensitivity only. Both slots must be bought. Hold one lot fixed."""
    groups = {}
    for cart, i in pairs:
        _, head, chest = cart
        if not (head and chest):
            continue
        fixed = {"head": head, "chest": chest}[slot]
        options = groups.setdefault(fixed, {})
        options[i] = min(options.get(i, cart), cart)
    distinct = set()
    for options in groups.values():
        if len(options) > 5:
            distinct.add(tuple(sorted(options, key=options.get)))
    first = hit = 0
    worst = 0
    losses = [0.0, 0.0]
    for ids in distinct:
        # Stable ties use the cheapest feasible pair *with* the fixed lot.
        ranking = sorted(ids, key=lambda i: -float(priority[i]["priority"]))

        def gain(i):
            return full[i]["gain_pct"]

        winner = max(ids, key=gain)
        rank = ranking.index(winner) + 1
        worst = max(worst, rank)
        first += rank == 1
        hit += rank <= 5
        for j, k in enumerate([1, 5]):
            losses[j] = max(losses[j], gain(winner) - max(map(gain, ranking[:k])))
    return len(distinct), first, hit, worst, *losses


def read(data, carts, realm=REALM):
    lines = iter(data.decode().splitlines())
    require(
        next(lines, "").split("\t")
        == ["market", str(BUDGET), *map(str, MARKETS[realm][2])]
        and len(carts) == MARKETS[realm][2][-1],
        "market",
    )
    rows = csv.DictReader(lines, delimiter="\t")
    require(rows.fieldnames == COLUMNS, "columns")
    result = {}
    for row in rows:
        stage = row["stage"]
        by_id = result.setdefault(stage, {})
        index = int(row["index"])
        require(
            0 <= index < len(carts)
            and index not in by_id
            and int(row["rank"]) == len(by_id) + 1,
            ("rank", index),
        )
        require(
            None not in row
            and None not in row.values()
            and tuple(int(row[x]) for x in ("price_copper", "head_lot", "chest_lot"))
            == carts[index],
            ("cart", index),
        )
        by_id[index] = row
        if stage == "static":
            score = float(row["priority"])
            require(
                isfinite(score)
                and score > 0
                and all(row[k] == "-" for k in COLUMNS[7:]),
                "priority",
            )
        else:
            require(
                stage in ("full", "pick")
                and not row["priority"]
                and row["contender"] in ("0", "1"),
                "stage",
            )
            for k in COLUMNS[7:11]:
                row[k] = float(row[k])
                require(isfinite(row[k]), k)
            require(
                row["dps"] > 0 and row["se"] >= 0 and row["gain_se_pp"] >= 0, "estimate"
            )
    if "full" in result:
        # All indices are unique and in range, so matching length is exhaustive.
        require(len(result) == 1 and len(result["full"]) == len(carts), "full coverage")
    for stage, rows in result.items():
        key = "priority" if stage == "static" else "gain_pct"
        require(
            list(rows) == sorted(rows, key=lambda i: (-float(rows[i][key]), i)), "order"
        )
        if stage == "static":
            continue
        require(
            0 in rows and rows[0]["gain_pct"] == rows[0]["gain_se_pp"] == 0, "baseline"
        )
        lower = max(r["gain_pct"] - 2 * r["gain_se_pp"] for r in rows.values())
        for r in rows.values():
            ratio = r["dps"] / rows[0]["dps"]
            require(isclose(100 * (ratio - 1), r["gain_pct"], abs_tol=1e-8), "gain")
            a = 100 * r["se"] / rows[0]["dps"]
            b = 100 * ratio * rows[0]["se"] / rows[0]["dps"]
            require(
                abs(a - b) - 1e-8 <= r["gain_se_pp"] <= a + b + 1e-8, "paired error"
            )
            require(
                int(r["contender"])
                == int(r["gain_pct"] + 2 * r["gain_se_pp"] >= lower),
                "band",
            )
    return result


def purchase_predictions(priority):
    """Rust ranks the purchases separately and always verifies index zero."""
    purchases = islice((i for i in priority if i != 0), 5)
    return {i: dict(priority[i], rank=str(rank)) for rank, i in enumerate(purchases, 1)}


def thresholds(carts, priority, full):
    leaders = []
    trials = hits = won = 0
    top = []
    winner = None
    for price, indices in groupby(range(len(carts)), key=lambda i: carts[i][0]):
        ids = list(indices)
        # Keep the diagnostic first choice over *all* options, but test
        # coverage on the same five purchases plus baseline as GearScreen.
        top = sorted(
            top + [i for i in ids if i != 0], key=lambda i: int(priority[i]["rank"])
        )[:5]
        first = min([0, *top], key=lambda i: int(priority[i]["rank"]))
        winner = min(
            ids + ([] if winner is None else [winner]),
            key=lambda i: int(full[i]["rank"]),
        )
        trials += 1
        hits += winner == 0 or winner in top
        won += winner == first
        if not leaders or leaders[-1][1:] != (first, winner):
            leaders.append((price, first, winner))
    return trials, hits, won, leaders


def measurements(folder, realm):
    manifest = {}
    with (folder / "runs.csv").open() as src:
        reader = csv.reader(src)
        require(next(reader) == HEADER, "header")
        for spec, row in zip(jobs(realm), reader, strict=True):
            job, mode, *args = spec
            require(
                len(row) == len(HEADER) and row[:7] == [job, *arguments(mode, *args)],
                job,
            )
            wall, user, sys_cpu, rss = map(float, row[7:-1])
            require(
                all(isfinite(x) and x >= 0 for x in (wall, user, sys_cpu, rss))
                and min(wall, user + sys_cpu, rss) > 0,
                job,
            )
            manifest[job] = mode, (wall, user + sys_cpu, rss / 1024), row[-1]
    return manifest


def check(folder, realm=REALM):
    carts, pairs = candidates(realm)
    curve = read((folder / "curve.tsv").read_bytes(), carts, realm)
    require(set(curve) == {"static"} and len(curve["static"]) == len(carts), "curve")
    priorities = curve["static"]
    first = purchase_predictions(priorities)
    results = {}
    costs = {}
    for job, (mode, cost, digest) in measurements(folder, realm).items():
        costs[job] = cost
        data = checked(folder / f"{job}.tsv", digest)
        phases = read(data, carts, realm)
        require(
            list(phases)
            == {"static": ["static"], "pick": ["static", "pick"], "full": ["full"]}[
                mode
            ],
            job,
        )
        if mode != "full":
            require(phases["static"] == first, job)
        if mode == "pick":
            require(set(phases["pick"]) == set(first) | {0}, job)
        results[job] = phases[mode]
    for name in ("static", "pick", "serial", "check", "full"):
        wall, cpu, rss = zip(*(v for k, v in costs.items() if k.startswith(name)))
        print(name, "wall, CPU, peak MiB", median(wall), median(cpu), max(rss))
    full = results["full"]
    winner = next(iter(full))
    print("full leader", winner, full[winner])
    print("higher precision within picks", next(iter(results["check"])))
    print("screen rank of full leader", priorities[winner]["rank"])
    print("full ranks of five", [int(full[i]["rank"]) for i in first])
    print("contenders", sum(int(r["contender"]) for r in full.values()))
    print(
        "budget thresholds, hits, wins and changes", thresholds(carts, priorities, full)
    )
    for slot in ("head", "chest"):
        print(
            "fixed",
            slot,
            "groups, wins, top five, worst rank, max loss pp at 1 and 5",
            fixed_purchases(pairs, slot, priorities, full),
        )
    picks = [results[f"pick{i}"] for i in range(1, 4)]
    print("verified leaders", [next(iter(r)) for r in picks])
    differences = [
        abs(r[i]["gain_pct"] - full[i]["gain_pct"]) for r in picks for i in first if i
    ]
    print("mean and max abs gain delta pp", mean(differences), max(differences))
    print(
        "full / median pick",
        costs["full"][0] / median(costs[f"pick{i}"][0] for i in range(1, 4)),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--run", type=Path, nargs=2, metavar=("BINARY", "NEW_FOLDER"))
    mode.add_argument("--check", type=Path)
    parser.add_argument("--realm", type=int, choices=MARKETS, default=REALM)
    args = parser.parse_args()
    if args.run:
        run(*args.run, realm=args.realm)
    check(args.check or args.run[1], args.realm)
