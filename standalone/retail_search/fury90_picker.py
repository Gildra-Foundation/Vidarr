"""Collect physical purchases and rank supplied candidate values with stable price ties."""

import json

from .fury90_outfits import pools, verify_levels


def emit(f, row):
    print(json.dumps(row, separators=(",", ":")), file=f)


def record(scope, key, plan):
    return dict(
        **plan.receipt(scope),
        commands=key,
        total=plan.cost,
        enhancements=plan.enhancements.parts if plan.enhancements else (),
    )


def collect(root, out):
    groups = {}
    jobs = {}
    with (out / "offers.jsonl").open("x") as f, (out / "gear.jsonl").open(
        "x"
    ) as receipts:
        for scope, base, rows in pools(root):
            groups[scope] = rows
            for key, plan in rows.items():
                if len(plan.picks) > 1 or plan.enhancements:
                    plan.verify(root, scope, base)
                    if plan.picks:
                        print(json.dumps(plan.receipt(scope)), file=receipts)
                jobs.setdefault(key, plan)
                emit(f, record(scope, key, plan))
    if len(groups) != 12:
        raise ValueError("unverified realm")
    return groups, jobs


def shortlist(groups, ratios, n):
    def rank(rows, key):
        return -ratios[key], rows[key].cost, key

    return {
        scope: {k: rows[k] for k in sorted(rows, key=lambda key: rank(rows, key))[:n]}
        for scope, rows in groups.items()
    }


def flatten(groups):
    return {k: v for rows in groups.values() for k, v in rows.items()}


def ratios(jobs, scores):
    if scores.keys() != jobs.keys() | {()}:
        raise ValueError("incomplete SimC results")
    for key, plan in jobs.items():
        verify_levels(plan, scores[key])
    return {k: row["dps"] / row["base"] for k, row in scores.items() if k}


def resolved(plan, owned, passive):
    """Only incoming combat metadata may change. Keep the physical search intact."""
    if passive is None or all(p.item is not None for p in plan.picks):
        return plan
    candidate = passive.resolve(plan, owned)
    if candidate is None:
        return plan
    from dataclasses import replace

    if (
        len(plan.picks) != len(candidate.picks)
        or plan.parts != candidate.parts
        or plan.enhancements != candidate.enhancements
        or any(
            new.item is None
            or new.item.ident != new.equip["itemId"]
            or replace(new, item=old.item) != old
            or (old.item is not None and old.item != new.item)
            for old, new in zip(plan.picks, candidate.picks, strict=True)
        )
    ):
        raise ValueError("invalid passive resolution")
    return candidate
