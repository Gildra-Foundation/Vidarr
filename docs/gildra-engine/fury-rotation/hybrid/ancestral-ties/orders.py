"""Reproduce the two strict insertion tests for the pinned four-record array."""

import csv
from itertools import permutations, product
from pathlib import Path
import sys

INITIAL = (0, 1, 2, 3)
NAMES = "CHMV"
CASES = tuple(product(range(4), repeat=4))


def insert(ratings, previous):
    order = list(previous)
    for i in range(1, len(order)):
        new = order[i]
        if ratings[new] > ratings[order[0]]:
            order[1 : i + 1] = order[:i]
            order[0] = new
        else:
            # At least the first element is >= the new element.
            j = i
            while j and ratings[new] > ratings[order[j - 1]]:
                order[j] = order[j - 1]
                j -= 1
            order[j] = new
    return tuple(order)


def names(order):
    return "".join(NAMES[i] for i in order)


def pair(order):
    return frozenset(order[:2])


def check(ratings, previous, result):
    # Independent invariant: higher ratings lead, equal records preserve
    # their relative positions in the incoming vector, including prior uses.
    if set(result) != set(range(4)) or len(result) != 4:
        raise ValueError(f"lost entry {ratings} {previous}")
    for i, a in enumerate(result):
        for b in result[i + 1 :]:
            if ratings[a] < ratings[b] or (
                ratings[a] == ratings[b] and previous.index(a) > previous.index(b)
            ):
                raise ValueError(f"wrong order {ratings} {previous} {result}")


def enumerate_cases(step=insert):
    all_orders = tuple(permutations(range(4)))
    initial = [step(r, INITIAL) for r in CASES]
    if set(initial) != set(all_orders):
        raise ValueError("unreachable history")
    for ratings, fixed in zip(CASES, initial):
        check(ratings, (0, 1, 2, 3), fixed)
        outcomes = {}
        for history in all_orders:
            result = step(ratings, history)
            check(ratings, history, result)
            if step(ratings, result) != result:
                raise ValueError("changed on identical ratings")
            outcomes[history] = pair(result)
        tied = ratings[fixed[1]] == ratings[fixed[2]]
        possible = len(set(outcomes.values()))
        if tied != (possible > 1):
            raise ValueError("invalid cutoff")
        # All 256 previous vectors, counting each one with multiplicity.
        changes = sum(outcomes[order] != pair(fixed) for order in initial)
        yield (*ratings, names(fixed), names(fixed[:2]), int(tied), possible, changes)


def main(path):
    rows = list(enumerate_cases())
    with path.open("x", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(
            "C H M V order first_two cutoff_tie pairs_by_history changed_membership".split()
        )
        writer.writerows(rows)
    print("rating_vectors", len(rows))
    print("cutoff_ties", sum(r[6] for r in rows))
    print(
        "distinct_weak_orders",
        len({tuple(sorted(set(r)).index(x) for x in r) for r in CASES}),
    )
    print("histories_with_fixed_and_repeated_ratings", len(rows) * 24)
    print("ordered_two_press_inputs", len(rows) ** 2)
    print("changed_membership_after_prior_order", sum(r[8] for r in rows))
    print("all_equal", names(insert((5, 5, 5, 5), INITIAL)))
    base = (100, 92, 92, 60)
    old = insert((100, 92, 99, 60), INITIAL)
    print("cutoff_from_initial", names(insert(base, INITIAL)))
    print("cutoff_after", names(old), names(insert(base, old)))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
