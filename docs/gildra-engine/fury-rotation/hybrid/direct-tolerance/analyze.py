"""Replay saved paired upper bounds. No solver, new draws or item re-ranking."""

import csv
from dataclasses import dataclass
from hashlib import sha256
import json
from math import isclose, isfinite
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
DIRECT = HERE.parent / "direct-market"
RETRY = HERE.parent / "market-retry/runs"
WIDTH = 3.2
TOLERANCES = (0, 0.01, 0.02, 0.05, 0.1, 0.2)
NAMES = ("Elkardia", "MID1", "MID2")


def require(ok, label):
    if not ok:
        raise ValueError(label)


def advance(seed, groups):
    return (seed + groups * (0x9E3779B97F4A7C15 << 32)) % 2**64


def load(folder, pattern):
    (src,) = folder.glob(pattern)
    (timing,) = csv.DictReader((folder / "time.csv").read_text().splitlines())
    raw = src.read_bytes()
    require(sha256(raw).hexdigest() == timing["digest"], src)
    return json.loads(raw)


def write(root, name, rows):
    with (root / name).open("w") as out:
        writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


@dataclass(frozen=True)
class Bound:
    groups: int
    equipped: float
    winner: int
    challenger: int
    rank: int
    delta: float
    se: float
    upper_pp: float


def evaluate(stage, seed, groups, carts):
    rows = stage["ranking"]
    require(stage["seed"] == seed and stage["groups"] == groups, "sample")
    require(len(rows) == 6 and {x["index"] for x in rows} == set(carts), "IDs")
    leader = rows[0]
    base = next(r["dps"] for r in rows if r["index"] == 0)
    require(isfinite(base) and base > 0, "denominator")
    bounds = []
    for rank, row in enumerate(rows, 1):
        gap = row["vs_leader"]
        delta = gap["delta_dps"]
        error = gap["se_dps"]
        require(gap["index"] == leader["index"], "local winner")
        require(carts[row["index"]] == (row["lots"], row["price"]), "offer")
        require(
            isfinite(delta) and delta == row["dps"] - leader["dps"] and delta <= 0,
            "delta",
        )
        require(isfinite(error) and error >= 0, "standard error")
        require(
            isclose(row["gain_pct"], (row["dps"] / base - 1) * 100, abs_tol=1e-8),
            "gain",
        )
        if rank == 1:
            require((delta, error) == (0, 0), "self")
            continue
        value = (delta + WIDTH * error) / base * 100
        require(isfinite(value), "bound")
        bounds.append(
            Bound(
                groups, base, leader["index"], row["index"], rank, delta, error, value
            )
        )
    largest = max(bounds, key=lambda b: b.upper_pp)
    c = stage["contrasts"]
    require(
        (c["width_se"], c["pair_count"], c["unresolved"])
        == (WIDTH, 15, largest.upper_pp >= 0),
        "decision",
    )
    return largest


def references(case, direct, previous, close):
    # ID and price are local to the same snapshot. Match the entire input.
    def match(row):
        (i,) = [
            k
            for k, d in enumerate(direct)
            if row["actor"] == d["actor"] and row["audit"] == d["audit"]
        ]
        frozen = row["frozen"]
        require(
            frozen
            == dict(direct[i]["frozen"], seed=frozen["seed"], groups=frozen["groups"]),
            "frozen",
        )
        return i

    controls = load(RETRY / (case + "-control"), "control-*.json")
    full = {}
    for c in controls:
        i = match(c)
        r = c["control"]
        require(
            r["seed"] == c["frozen"]["seed"] != direct[i]["checked"]["seed"]
            and r["groups"] == 4096,
            "control",
        )
        require(
            len(r["ranking"])
            == c["frozen"]["unique"]
            == len({v["index"] for v in r["ranking"]}),
            "full size",
        )
        full[i] = r["ranking"]
    require(len(full) == 3, "control count")
    for d, p in zip(direct, previous, strict=True):
        require(all(d[k] == p[k] for k in ("actor", "audit", "frozen")), "archive")
        for stage in ("checked", "refined"):
            if stage not in d or stage not in p:
                continue
            before, now = p[stage], d[stage]
            require(
                (before["seed"], before["groups"]) == (now["seed"], now["groups"]),
                "matched seed",
            )
            require(
                before["ranking"]
                == [
                    {k: v for k, v in x.items() if k != "vs_leader"}
                    for x in now["ranking"]
                ],
                "old ranking",
            )
    high = {match(row): row for row in close} if case == "equipped" else {}
    require(len(high) == (5 if case == "equipped" else 0), "high size")
    return full, high


def vectors():
    result = {}
    with (HERE.parent / "plate-partition/keys.tsv").open() as source:
        for v in csv.DictReader(source, delimiter="\t"):
            table = result.setdefault((v["case"], int(v["job"])), {})
            key = tuple(
                int(v[k])
                for k in "strength armor bonus crit haste mastery vers".split()
            )
            table[int(v["index"])] = (key, [int(v["head"]), int(v["chest"])])
    require(len(result) == 84, "key inventory")
    return result


def sizes(ids, keys, case, cap=6):
    batches = []
    for actor in range(3):
        jobs = [i for i in ids if i % 3 == actor]
        for j in range(0, len(jobs), cap):
            batches.append(
                len(set().union(*(keys[case, i] for i in jobs[j : j + cap])))
            )
    require(max(batches, default=0) <= 33, "solver cap")
    return sum(batches)


def scenario(label, case, records, verdicts, refs, keys, details):
    ids = list(records)
    primary = sizes(ids, keys, case)
    for tolerance in TOLERANCES:
        refine = []
        changed = []
        strict = []
        unresolved = []
        misses = []
        used = []
        for i, row in records.items():
            first, last = verdicts[i]
            if first.upper_pp >= tolerance:
                require("refined" in row, "unobserved second pass")
                refine.append(i)
                final = last
            else:
                final = first
            if final.winner != last.winner:
                changed.append(i)
            if final.upper_pp >= 0:
                strict.append(i)
            if final.upper_pp >= tolerance:
                unresolved.append(i)
            if i in refs:
                reference = refs[i]
                winner = reference[0]
                purchase = next(r for r in reference if r["index"] != 0)
                by_id = {x["index"]: x for x in reference}
                for x in row["checked"]["ranking"]:
                    other = by_id[x["index"]]
                    require(
                        (x["lots"], x["price"]) == (other["lots"], other["price"]),
                        "same cart",
                    )
                pick = by_id[final.winner]
                denom = by_id[0]["dps"]
                lost = 100 * (winner["dps"] - pick["dps"]) / denom
                se = (
                    100 * pick["vs_leader"]["se_dps"] / denom
                    if "vs_leader" in pick
                    else ""
                )
                if winner["index"] != final.winner:
                    misses.append(i)
                details.append(
                    dict(
                        series=label,
                        threshold_pp=tolerance,
                        job=i,
                        realm=row["audit"]["realm"],
                        chosen=final.winner,
                        reference=winner["index"],
                        best_purchase=purchase["index"],
                        best_purchase_outside_five=int(
                            purchase["index"]
                            not in {r["index"] for r in row["checked"]["ranking"]}
                        ),
                        price=pick["price"],
                        reference_price=winner["price"],
                        loss_pp=lost,
                        paired_se_pp=se,
                    )
                )
                used.append(lost)
        yield dict(
            series=label,
            threshold_pp=tolerance,
            requests=len(ids),
            refinements=len(refine),
            elkardia=sum(i % 3 == 0 for i in refine),
            mid1=sum(i % 3 == 1 for i in refine),
            mid2=sum(i % 3 == 2 for i in refine),
            distinct_lists=len({(i % 3, keys[case, i]) for i in refine}),
            fixed6_candidates=sizes(refine, keys, case),
            fixed6_with_first=primary + 4 * sizes(refine, keys, case),
            one_batch_per_actor=sizes(refine, keys, case, 32),
            open_at_threshold=len(unresolved),
            open_at_zero=len(strict),
            changed=len(changed),
            changed_jobs=" ".join(map(str, changed)),
            references=len(used),
            misses=len(misses),
            worst_loss_pp=max(used, default=""),
            refined_jobs=" ".join(map(str, refine)),
        )


def analyze(root):
    root.mkdir(exist_ok=True)
    stats = vectors()
    observations = []
    summaries = []
    comparisons = []
    keys = {}
    close = json.loads((DIRECT / "close.json").read_bytes())
    for case in ("pinned", "equipped"):
        folder = DIRECT / "runs" / case
        main = load(folder, "plate-*.json")
        old = load(RETRY / case, "plate-*.json")
        log = json.loads((folder / "resources.jsonl").read_bytes())
        require(
            len(main) == 42 and log["complete"]["jobs"] == [r["summary"] for r in main],
            "series",
        )
        full, high = references(case, main, old, close["rows"])
        if high:
            require(len(close["complete"]["jobs"]) == 5, "close decisions")
            for r, summary in zip(
                high.values(), close["complete"]["jobs"], strict=True
            ):
                r["summary"] = summary
        normal = dict(enumerate(main))
        for label, records in [(case, normal), ("close", high)]:
            if not records:
                continue
            decisions = {}
            for i, r in records.items():
                strong = label == "close"
                groups = 65536 if strong else 4096
                original = 634577 if case == "pinned" else 921753
                seed = advance(original, 4096 + 16384) if strong else original
                require(
                    (r["frozen"]["seed"], r["frozen"]["groups"]) == (seed, groups),
                    "initial seed",
                )
                carts = {
                    p["index"]: (p["lots"], p["price"])
                    for p in r["frozen"]["predictions"]
                }
                carts[0] = ([0, 0], 0)
                table = stats[case, i]
                require(
                    {k: v[0] for k, v in carts.items()}
                    == {k: v[1] for k, v in table.items()},
                    "vector IDs",
                )
                keys[case, i] = frozenset(v[0] for v in table.values())
                require(len(keys[case, i]) == 6, "vectors")
                first = evaluate(r["checked"], seed, groups, carts)
                require(("refined" in r) == (first.upper_pp >= 0), "missing refinement")
                last = first
                if "refined" in r:
                    last = evaluate(
                        r["refined"], advance(seed, groups), groups * 4, carts
                    )
                for item in [first] + ([last] if last is not first else []):
                    observations.append(
                        dict(
                            series=label,
                            job=i,
                            actor=NAMES[i % 3],
                            snapshot=r["audit"]["snapshot"],
                            realm=r["audit"]["realm"],
                            **vars(item)
                        )
                    )
                require(
                    r["summary"]
                    == dict(
                        stage="checked" if first is last else "refined",
                        leader=last.winner,
                        no_purchase=not last.winner,
                        unresolved=last.upper_pp >= 0,
                    ),
                    "zero tolerance",
                )
                decisions[i] = first, last
            if label != "close":
                require(
                    sizes(records, keys, case)
                    == sum(
                        b["candidates"]
                        for b in log["resources"]["verification_batches"]
                    ),
                    "initial batch sizes",
                )
                recorded = log["resources"]["refinement_batches"]
                require(
                    sizes([i for i, r in records.items() if "refined" in r], keys, case)
                    == sum(b["candidates"] for b in recorded),
                    "batch sizes",
                )
            references_here = {i: r["refined"]["ranking"] for i, r in high.items()}
            for name, refs in (
                [(label, full), ("ordinary_vs_close", references_here)]
                if label != "close"
                else [(label, references_here)]
            ):
                if refs:
                    summaries.extend(
                        scenario(
                            name, case, records, decisions, refs, keys, comparisons
                        )
                    )
    write(root, "bounds.csv", observations)
    write(root, "policies.csv", summaries)
    write(root, "comparisons.csv", comparisons)


if __name__ == "__main__":
    analyze(Path(sys.argv[1]))
