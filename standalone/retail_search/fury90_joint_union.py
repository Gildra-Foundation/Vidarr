"""Out-of-timer SimC cross-check over the union of two independently proposed markets."""

import argparse
import csv
from dataclasses import dataclass
import json
from pathlib import Path
from statistics import mean

from .fury90_cold_report import execute
from .fury90_joint_audit import read, verify
from .fury90_pair_check import direct
from .fury90_picker import FINAL_SEED, SCREEN_SEED, flatten, ratios, shortlist
from .fury90_screen import confirm, screen
from .fury_report import write

LONG_SEED = 811937


def merge(left, right):
    if left.keys() != right.keys():
        raise ValueError("unmatched realms")
    groups = {}
    for s, a in left.items():
        b = right[s]
        for k in a.keys() & b.keys():
            if a[k].cost != b[k].cost or a[k].parts != b[k].parts:
                raise ValueError("different prices or auctions for the same outfit")
        groups[s] = a | b
    return groups


def consistent(left, right):
    if (
        () not in left
        or () not in right
        or any(left[k] != right[k] for k in left.keys() & right.keys())
    ):
        raise ValueError("native results changed on an overlapping command")


def simulate(root, path, plans, n, seed, workers, replay, standalone=False):
    if replay:
        result = read(path / "scores.jsonl", n, seed)
    elif standalone:
        result = confirm(root, path, plans, n, seed, workers, overlap=True)
    else:
        result = screen(root, path, plans, n, seed, workers, balance=True)
    ratios(plans, result)
    return result


@dataclass
class Union:
    groups: dict
    first: dict
    refined: dict
    finalists: dict
    final: dict
    missing: int


def crosscheck(root, out, reference, hybrid, workers, replay):
    groups = merge(reference.groups, hybrid.groups)
    plans = flatten(groups)
    missing = {k: p for k, p in plans.items() if k not in reference.native}
    first = reference.native.copy()
    print("extra native screens", len(missing), flush=True)
    if missing:
        more = simulate(root, out / "extra", missing, 20, SCREEN_SEED, workers, replay)
        consistent(first, more)
        first.update(more)
    consistent(first, hybrid.native)
    refined = shortlist(groups, ratios(plans, first), 16)
    second = simulate(
        root, out / "second", flatten(refined), 200, SCREEN_SEED, workers, replay
    )
    finalists = shortlist(refined, ratios(flatten(refined), second), 5)
    final = simulate(
        root, out / "final", flatten(finalists), 750, FINAL_SEED, workers, replay, True
    )
    consistent(reference.final, final)
    consistent(hybrid.final, final)
    return Union(groups, first, refined, finalists, final, len(missing))


def choose(union, reference, hybrid):
    """Cover both funnels, the strongest new receipt in each market and every depth."""
    finalists = merge(merge(reference.finalists, hybrid.finalists), union.finalists)
    tests = flatten(finalists)
    extra = reference.extra | hybrid.extra
    cohorts = {k: "finalist" for k in tests}

    def add(rows, label):
        if rows:
            k = min(rows, key=lambda k: (-union.first[k]["dps"], rows[k].cost, k))
            tests.setdefault(k, rows[k])
            cohorts.setdefault(k, label)

    for scope, group in union.groups.items():
        added = reference.additional[scope] | hybrid.additional[scope]
        for opaque in (True, False):
            add(
                {
                    k: p
                    for k, p in group.items()
                    if k in added and any(x.item is None for x in p.picks) == opaque
                },
                "joint",
            )
    for n in range(2, 17):
        add({k: p for k, p in extra.items() if len(p.picks) == n}, "depth")
    return finalists, tests, cohorts


def gain(a, b):
    return 100 * (a / b - 1)


def errors(tests, cohorts, observed, predicted, hybrid):
    rows = []
    for k, p in tests.items():
        native = observed[k]["dps"]
        d = gain(native, observed[()]["dps"])
        supported = k in predicted
        if supported != all(v.item is not None for v in p.picks):
            raise ValueError("wrong coverage branch")
        rows.append(
            dict(
                group=cohorts[k],
                depth=len(p.picks),
                enhanced=int(bool(p.enhancements)),
                commands=json.dumps(k, separators=(",", ":")),
                simc=native,
                simc_se=observed[k]["se"],
                simc_pp=d,
                rust=predicted.get(k, ""),
                error_pct=gain(predicted[k], native) if supported else "",
                delta_error_pp=(
                    gain(predicted[k], predicted[()]) - d if supported else ""
                ),
                screen_error_pp=(
                    gain(hybrid.rust[k]["dps"], hybrid.rust[()]["dps"]) - d
                    if k in hybrid.rust and k
                    else ""
                ),
            )
        )
    return rows


def result_rows(union, reference, hybrid, finalists, observed):
    for scope, group in union.groups.items():

        def best(plans, scores):
            return min(
                [(), *plans],
                key=lambda k: (-scores[k]["dps"], group[k].cost if k else 0, k),
            )

        pool = finalists[scope]
        winner = best(pool, observed)
        h = hybrid.winners[scope]
        r = reference.winners[scope]
        u = best(union.finalists[scope], union.final)
        top = hybrid.finalists[scope]
        picked = best(top, observed)

        def long(k):
            return gain(observed[k]["dps"], observed[()]["dps"])

        yield dict(
            snapshot=scope[0],
            realm=scope[1],
            union=len(group),
            hybrid_only=len(group) - len(reference.groups[scope]),
            native_only=len(group) - len(hybrid.groups[scope]),
            native_extra16=len(
                reference.refined[scope].keys() & reference.additional[scope]
            ),
            hybrid_extra16=len(hybrid.refined[scope].keys() & hybrid.additional[scope]),
            native_extra5=len(
                reference.finalists[scope].keys() & reference.additional[scope]
            ),
            hybrid_extra5=len(top.keys() & hybrid.additional[scope]),
            native_in_five=int(r in top or not r),
            native_same=int(r == h),
            union_in_five=int(u in top or not u),
            union_same=int(u == h),
            native_pp=gain(reference.final[r]["dps"], reference.final[()]["dps"]),
            hybrid_pp=gain(hybrid.final[h]["dps"], hybrid.final[()]["dps"]),
            union_pp=gain(union.final[u]["dps"], union.final[()]["dps"]),
            long_pool=len(pool),
            long_in_five=int(winner in top or not winner),
            long_same=int(winner == h),
            long_pp=long(winner),
            long_shortlist_loss_pp=long(winner) - long(picked),
            long_chosen_loss_pp=long(winner) - long(h),
            hybrid_copper=group[h].cost if h else 0,
            long_copper=group[winner].cost if winner else 0,
        )


def coverage(root, path):
    source = (
        Path(__file__).resolve().parents[2] / "docs/gildra-engine/fury90-pairs-m89.csv"
    )

    def rows(file):
        with file.open() as stream:
            return list(csv.DictReader(stream))

    reference = rows(source)
    measured = [
        rows(root / name / "picker/coverage.csv")
        for name in ("m90-reference", "m90-hybrid")
    ]
    groups = {}
    for expected, native, hybrid in zip(reference, *measured, strict=True):
        if (
            any(
                native[k] != expected[k] or hybrid[k] != expected[k]
                for k in list(expected)[:14]
            )
            or native["direct_classes"] != hybrid["direct_classes"]
        ):
            raise ValueError("coverage changed since M89 or between paths")
        scope = native["snapshot"], native["realm"]
        r = groups.setdefault(scope, dict(snapshot=scope[0], realm=scope[1], pairs=0))
        r["pairs"] += 1
        for k in ("total", "affordable", "direct", "direct_classes", "native"):
            r[k] = r.get(k, 0) + int(native[k])
        for branch, record in (("native", native), ("hybrid", hybrid)):
            key = branch + "_frontier"
            r[key] = r.get(key, 0) + int(record["frontier"])
    if len(groups) != 12 or any(row["pairs"] != 120 for row in groups.values()):
        raise ValueError("incomplete pairs")
    write(path, list(groups.values()))


def run(root, out, pairs, rust, workers=6, replay=False, allocations=None):
    if allocations:
        if replay:
            raise ValueError("cannot replay a fresh run")
        for name, exe in (("m90-reference", None), ("m90-hybrid", rust)):
            execute(
                root,
                name,
                exe,
                workers,
                allocations,
                session=True,
                parallel=True,
                pairs=pairs,
            )
    if not replay:
        out.mkdir()
    coverage(root, out / "coverage.csv")
    reference = verify(root, "m90-reference", pairs, False)
    print(reference.times, flush=True)
    hybrid = verify(root, "m90-hybrid", pairs, True)
    print(hybrid.times, flush=True)
    if reference.times["workers"] != hybrid.times["workers"]:
        raise ValueError("different worker counts")
    union = crosscheck(root, out, reference, hybrid, workers, replay)
    finalists, tests, cohorts = choose(union, reference, hybrid)
    print("independent comparisons", len(tests), flush=True)
    observed = simulate(
        root, out / "long", tests, 2000, LONG_SEED, workers, replay, True
    )
    predicted = direct(out, tests, rust, workers, 2000, seed=LONG_SEED)
    write(out / "times.csv", [reference.times, hybrid.times])
    write(
        out / "results.csv",
        list(result_rows(union, reference, hybrid, finalists, observed)),
    )
    rows = errors(tests, cohorts, observed, predicted, hybrid)
    write(out / "errors.csv", rows)
    summary = []
    for name in ("all", "finalist", "joint", "depth"):
        batch = [v for v in rows if name == "all" or v["group"] == name]

        def metric(field):
            values = [abs(r[field]) for r in batch if r[field] != ""]
            return mean(values) if values else ""

        summary.append(
            dict(
                group=name,
                n=len(batch),
                rust=sum(r["rust"] != "" for r in batch),
                screened=sum(r["screen_error_pp"] != "" for r in batch),
                dps_mape=metric("error_pct"),
                gain_mae_pp=metric("delta_error_pp"),
                screen_mae_pp=metric("screen_error_pp"),
                equipped_native=observed[()]["dps"],
                equipped_rust=predicted[()],
            )
        )
    write(out / "accuracy.csv", summary)
    print(summary, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "out", "pairs", "rust"):
        p.add_argument(name, type=lambda s: Path(s).resolve())
    p.add_argument(
        "--allocations",
        type=lambda s: Path(s).resolve(),
        help="run both timed searches from raw auctions first",
    )
    p.add_argument("--workers", type=int, default=6)
    p.add_argument(
        "--replay",
        action="store_true",
        help="verify saved native data outside both timers",
    )
    run(**vars(p.parse_args()))
