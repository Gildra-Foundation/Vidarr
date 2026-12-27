"""Top distinct static stat vectors across three gems and two ring enchants.

The integer linear response is a proposal score, never a combat prediction.
The two stock pools are disjoint. Both have already been independently
collapsed to the cheapest receipt per vector by fury90_bundles.groups.
"""

from dataclasses import replace
from .fury90_bundles import groups
from .fury90_gems import BUDGET, quote
from .fury90_combat import control, line
from .fury_rank import score

AXES = ("strength", "crit", "haste", "mastery", "versatility")
STEPS = (32, 64, 96)


def probe(owned, axis, step):
    host = owned["NECK"]
    stats = [host.strength, *host.ratings]
    stats[axis] += step
    updated = replace(host, strength=stats[0], ratings=tuple(stats[1:]))
    return line({**owned, "NECK": updated}, {})


def response(out, exe, workers, *, expected=False):
    raw, owned = control()
    path = out / "sensitivity.simc"
    path.write_text(raw)
    probes = [(i, step) for i in range(len(AXES)) for step in STEPS]
    inputs = [line(owned, {}), *(probe(owned, i, d) for i, d in probes)]
    if expected:
        from .fury90_expected import evaluate

        baseline, *states = evaluate(exe, path, inputs)
    else:
        baseline, *states = score(
            exe,
            path,
            inputs,
            500,
            workers,
            bloodlust=True,
            raid="combined,skyfury",
            provisions=True,
            seed=182721,
        )
    results = dict(zip(probes, states, strict=True))
    for i, axis in enumerate(AXES):
        # Least squares through the actual equipped point, only positive
        # perturbations. Integer milli-DPS avoids rank drift on tied sums.
        slope = sum(step * (results[i, step] - baseline) for step in STEPS) / sum(
            step**2 for step in STEPS
        )
        yield dict(
            axis=axis,
            milli_dps=round(1000 * slope),
            base=baseline,
            **{f"add_{d}": results[i, d] for d in STEPS},
        )


def leaders(left, right, weights, budget, k):
    """Return top k by score then price, including all possible ties at the cutoff during selection."""
    if (
        len(weights) != 5
        or not all(type(v) is int for v in weights)
        or k <= 0
        or budget < 0
    ):
        raise ValueError("invalid ranking")

    def ordered(rows):
        return sorted(
            (
                -sum(x * w for x, w in zip(row[1:6], weights, strict=True)),
                row[0],
                row[1:6],
                row[6],
            )
            for row in rows
            if row[0] <= budget
        )

    a, b = ordered(left), ordered(right)
    if not a or not b:
        return []
    best = {}
    cutoff = None
    for x, price, gem, g in a:
        if cutoff is not None and x + b[0][0] > cutoff:
            break
        for y, cost, scroll, e in b:
            value = x + y
            if cutoff is not None and value > cutoff:
                break
            total = price + cost
            if total > budget:
                continue
            stats = tuple(p + q for p, q in zip(gem, scroll, strict=True))
            rank = (value, total, stats, g, e)
            if stats in best and rank >= best[stats]:
                continue
            best[stats] = rank
            if len(best) > k:
                del best[max(best, key=best.get)]
            if len(best) == k:
                cutoff = max(best.values())[0]
    return sorted(best.values())


def propose(root, snapshot, weights, k):
    sockets, rings, gems, enchants = groups(root, snapshot, ())
    for value, price, stats, g, e in leaders(
        gems.vectors, enchants.vectors, weights, BUDGET, k
    ):
        choice = quote(gems.decode(g, sockets) + enchants.decode(e, rings))
        if (choice.strength, *choice.ratings) != stats or choice.cost != price:
            raise ValueError("different basket after repricing")
        if choice.parts:
            yield -value, choice
