"""Cross-check every history by an independent oracle and test actual faulty copies."""

import csv
from itertools import permutations, product
from pathlib import Path
import runpy
import tempfile

HERE = Path(__file__).resolve().parent
MUTANTS = [
    ("ctor_order", "INITIAL = (0, 1, 2, 3)", "INITIAL = (0, 2, 1, 3)"),
    ("reset_on_press", "order = list(previous)", "order = list(INITIAL)"),
    (
        "front_equal",
        "ratings[new] > ratings[order[0]]",
        "ratings[new] >= ratings[order[0]]",
    ),
    (
        "inner_equal",
        "ratings[new] > ratings[order[j - 1]]",
        "ratings[new] >= ratings[order[j - 1]]",
    ),
    ("reverse", "ratings[new] > ratings[order[0]]", "ratings[new] < ratings[order[0]]"),
    ("drop_versatility", "range(1, len(order))", "range(1, len(order) - 1)"),
    ("bias_first", "frozenset(order[:2])", "frozenset(order[:1])"),
    (
        "forget_history",
        "outcomes[order] != pair(fixed)",
        "outcomes[fixed] != pair(fixed)",
    ),
]


def verify(module):
    default = tuple(range(4))
    cases = tuple(product(range(4), repeat=4))
    predicted = list(module["enumerate_cases"]())
    with (HERE / "orders.csv").open() as stream:
        saved = list(csv.reader(stream))[1:]
    if [list(map(str, row)) for row in predicted] != saved:
        raise ValueError("table mismatch")
    for ratings in cases:
        for prior in permutations(default):
            expected = tuple(sorted(prior, key=lambda i: (-ratings[i], prior.index(i))))
            if module["insert"](ratings, prior) != expected:
                raise ValueError("order mismatch")
    # Independent exhaustive two-press check includes all equal values.
    changes = 0
    for first in cases:
        order = tuple(sorted(default, key=first.__getitem__, reverse=True))
        for second in cases:
            history = sorted(order, key=second.__getitem__, reverse=True)
            fixed = sorted(default, key=second.__getitem__, reverse=True)
            changes += set(history[:2]) != set(fixed[:2])
    if sum(row[-1] for row in predicted) != changes:
        raise ValueError("incorrect history count")


def main():
    source = (HERE / "orders.py").read_text()
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "orders.py"
        for name, old, new in [
            ("baseline", None, None),
            *MUTANTS,
            ("restored", None, None),
        ]:
            if old and source.count(old) != 1:
                raise ValueError(f"{name} must edit one site")
            path.write_text(source.replace(old, new) if old else source)
            module = runpy.run_path(str(path))
            try:
                verify(module)
            except ValueError as exc:
                if not old:
                    raise
                print(name, "killed", exc)
            else:
                if old:
                    raise AssertionError(f"{name} survived")
                print(name, "ok")


if __name__ == "__main__":
    main()
