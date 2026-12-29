"""Replay decisions from first-pass contrasts, independently price alternative schedules."""

from dataclasses import dataclass
from itertools import product
from math import inf, isfinite, sqrt
from pathlib import Path
import csv
import json
import sys

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
sys.path.insert(0, str(BASE / "direct-tolerance"))
from analyze import advance, evaluate, load, require, write

WIDTH = 3.2
NAMES = ("Elkardia", "MID1", "MID2")
POLICIES = {
    "fixed": ((4,), WIDTH),
    "2-4": ((2, 4), WIDTH),
    "2-3-4": ((2, 3, 4), WIDTH),
    "2-4-buffer": ((2, 4), 3.4),
    "2-4-wide": ((2, 4), 4.0),
    "always-2": ((2,), WIDTH),
}


def standard(gap, se):
    require(isfinite(gap) and isfinite(se) and gap >= 0 and se >= 0, "contrast")
    if gap == 0:
        return 0.0
    return gap / se if se else inf


def length(z, choices, target):
    # At exact equality the diagnostic is still unresolved.
    for k in choices:
        if z > target / sqrt(k):
            return k
    return choices[-1]


@dataclass(frozen=True)
class Request:
    actor: int
    vectors: frozenset
    close: frozenset
    z: float


def assignment(requests, ks):
    buckets = {}
    for req, k in zip(requests, ks, strict=True):
        buckets.setdefault(k, set()).update(req.vectors)
    return sum(k * len(v) for k, v in buckets.items()), len(buckets)


def costs(requests, choices, target):
    # A single physical block per actor is sufficient for all archived
    # confirmation requests. Keep separate cases and actors disjoint.
    require(
        0 < len(requests) <= 32 and len({r.actor for r in requests}) == 1, "mixed actor"
    )
    union = set().union(*(r.vectors for r in requests))
    require(len(union) <= 33, "capacity")
    ks = [length(r.z, choices, target) for r in requests]
    split, blocks = assignment(requests, ks)
    common = max(ks) * len(union)
    prefix = sum(max(k for r, k in zip(requests, ks) if v in r.vectors) for v in union)
    # Optimistic bound if all requests can read their own exact moments at
    # the end of their assigned prefix and can stop using unneeded vectors.
    restricted = sum(
        max((k for r, k in zip(requests, ks) if v in r.close), default=0) for v in union
    )
    # Exhaustive promotion of whole requests to longer permitted lengths.
    assignments = product(*([v for v in choices if v >= k] for k in ks))
    promoted, nblocks = min(assignment(requests, v) for v in assignments)
    require(restricted <= prefix <= promoted <= min(common, split), "accounting")
    return dict(
        n2=ks.count(2),
        n3=ks.count(3),
        n4=ks.count(4),
        common=common,
        split=split,
        blocks=blocks,
        promoted=promoted,
        promoted_blocks=nblocks,
        prefix=prefix,
        restricted=restricted,
    )


def extract(first, keys, actor, pick):
    # This function deliberately receives no confirmation data.
    ranked = first["ranking"]
    champion = ranked[0]["index"]
    require(
        len(keys) == len(ranked) == len(set(keys.values())) == 6
        and {t["index"] for t in ranked} == keys.keys(),
        "candidate IDs",
    )
    scored = []
    keep = {keys[0], keys[pick], keys[champion]}
    for rank, row in enumerate(ranked[1:], 2):
        g = row["vs_leader"]
        require(g["index"] == champion, "leader")
        z = standard(-g["delta_dps"], g["se_dps"])
        scored.append((z, rank, row["index"]))
        if z <= WIDTH:
            keep.add(keys[row["index"]])
    weakest = min(scored)
    return (
        Request(actor, frozenset(keys.values()), frozenset(keep), weakest[0]),
        weakest[1:],
    )


def inputs():
    for rev in ("deadline", "sync"):
        for case in ("pinned", "equipped"):
            p = BASE / "paired-summary" / rev / "runs" / case
            rows = load(p, "plate-*.json")
            require(len(rows) == 42, "size")
            yield rev + "-" + case, rows, json.loads(
                (p / "resources.jsonl").read_bytes()
            )["resources"], [i % 3 for i in range(42)], case, list(range(42))
    p = BASE / "budget-check/runs/plate"
    rows = load(p, "plate-*.json")
    require(len(rows) == 18, "budget size")
    yield "budget", rows, json.loads((p / "resources.jsonl").read_bytes())[
        "resources"
    ], [i % 3 for i in range(18)], None, list(range(18))
    obj = json.loads((BASE / "direct-market/close.json").read_bytes())
    rows = [
        dict(x, summary=y)
        for x, y in zip(obj["rows"], obj["complete"]["jobs"], strict=True)
    ]
    yield "high", rows, obj["resources"], [0] * 5, "equipped", [3, 9, 15, 27, 39]
    obj = json.loads((BASE / "paired-summary/close.jsonl").read_text().splitlines()[0])
    yield "budget-repeat", obj["rows"], obj["resources"], [2, 2], None, [5, 14]


def indexed_keys():
    mapped = {}
    with (BASE / "plate-partition/keys.tsv").open() as f:
        for x in csv.DictReader(f, delimiter="\t"):
            key = x["case"], int(x["job"]), int(x["index"])
            require(key not in mapped, "duplicate vector")
            mapped[key] = (
                [int(x["head"]), int(x["chest"])],
                tuple(
                    int(x[k])
                    for k in "strength armor bonus crit haste mastery vers".split()
                ),
            )
    require(len(mapped) == 504, "key count")
    return mapped


def keys_for(mapped, case, i, carts):
    out = {}
    for j, (lots, _) in carts.items():
        if case is None:
            # Valid only if measured refinement counts equal six for one
            # job or eleven for two. Checked per actor before pricing.
            out[j] = (i, j) if j else (None, 0)
        else:
            ids, key = mapped[case, i, j]
            require(lots == ids, "source lots")
            out[j] = key
    return out


def validate(name, rows, resources, actors, case, ids, mapped):
    pending = {}
    raw = []
    first_n = rows[0]["frozen"]["groups"]
    seed = rows[0]["frozen"]["seed"]
    for i, (r, a, local) in enumerate(zip(rows, actors, ids, strict=True)):
        frozen = r["frozen"]
        require((frozen["seed"], frozen["groups"]) == (seed, first_n), "pilot")
        opts = frozen["predictions"]
        carts = {x["index"]: (x["lots"], x["price"]) for x in opts}
        carts[0] = ([0, 0], 0)
        first = r["checked"]
        evaluate(first, seed, first_n, carts)
        keys = keys_for(mapped, case, local, carts)
        req, (rank, idx) = extract(first, keys, a, opts[0]["index"])
        active = req.z <= WIDTH
        require(active == ("refined" in r), "trigger")
        require(
            r["summary"]["stage"] == ("refined" if active else "checked"), "history"
        )
        if not active:
            continue
        pending[i] = req
        # The following observations are audit-only and never enter costs().
        last = r["refined"]
        evaluate(last, advance(seed, first_n), 4 * first_n, carts)
        after, (rank2, idx2) = extract(last, keys, a, opts[0]["index"])
        leader = last["ranking"][0]["index"]
        require(
            r["summary"]["leader"] == leader
            and r["summary"]["unresolved"] == (after.z <= WIDTH),
            "final",
        )
        k = length(req.z, (2, 4), WIDTH)
        raw.append(
            dict(
                case=name,
                job=i,
                source=local,
                actor=NAMES[a],
                n=first_n,
                limiting_rank=rank,
                limiting_id=idx,
                z=req.z,
                k24=k,
                k234=length(req.z, (2, 3, 4), WIDTH),
                kept=len(req.close),
                leader=first["ranking"][0]["index"],
                leader4=leader,
                retained_leader=int(keys[leader] in req.close),
                rank4=rank2,
                id4=idx2,
                retained_limiting=int(keys[idx2] in req.close),
                z4=after.z,
                proxy_z=after.z * sqrt(k / 4),
                unresolved4=int(after.z <= WIDTH),
            )
        )
    return pending, raw


def prices(name, resources, pending, n):
    primary = resources["verification_batches"]
    initial = sum(b["candidates"] for b in primary)
    batches = resources["refinement_batches"]
    require(
        sorted(i for b in batches for i in b["jobs"]) == sorted(pending), "allocation"
    )
    fixed = 4 * sum(b["candidates"] for b in batches)
    groups = {}
    for b in batches:
        group = [pending[i] for i in b["jobs"]]
        actor = group[0].actor
        require(actor not in groups, "duplicate actor")
        require(
            len(set().union(*(r.vectors for r in group))) == b["candidates"],
            "physical reuse",
        )
        groups[actor] = group
    actors = []
    totals = []
    for policy, (lengths, target) in POLICIES.items():
        items = []
        for a, g in groups.items():
            item = costs(g, lengths, target)
            actors.append(dict(case=name, actor=NAMES[a], policy=policy, **item))
            items.append(item)
        attr = lambda k: sum(item[k] for item in items)
        if policy == "fixed":
            require(attr("split") == fixed, "fixed")
        totals.append(
            dict(
                case=name,
                policy=policy,
                n=n,
                primary=initial,
                fixed=fixed,
                **{
                    k: attr(k)
                    for k in (
                        "n2",
                        "n3",
                        "n4",
                        "common",
                        "split",
                        "blocks",
                        "promoted",
                        "promoted_blocks",
                        "prefix",
                        "restricted",
                    )
                },
                split_work=(initial + attr("split")) * n,
                split_saved_pct=round(
                    100 * (fixed - attr("split")) / (initial + fixed), 4
                ),
                prefix_work=(initial + attr("prefix")) * n,
                prefix_saved_pct=round(
                    100 * (fixed - attr("prefix")) / (initial + fixed), 4
                ),
                local_pair_units=15 * sum(k * attr("n" + str(k)) for k in (2, 3, 4)),
            )
        )
    return actors, totals


def main(folder):
    folder.mkdir(exist_ok=True)
    mapped = indexed_keys()
    details = []
    actors = []
    totals = []
    for sample in inputs():
        name, rows, res, *_ = sample
        pending, raw = validate(*sample, mapped)
        entries, summary = prices(name, res, pending, rows[0]["frozen"]["groups"])
        details.extend(raw)
        actors.extend(entries)
        totals.extend(summary)
    write(folder, "requests.csv", details)
    write(folder, "actors.csv", actors)
    write(folder, "policies.csv", totals)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
