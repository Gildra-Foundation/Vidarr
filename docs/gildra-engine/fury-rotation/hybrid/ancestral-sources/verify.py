"""Cross-check all possible four-stat orderings and exercise independent audit mutations."""

import contextlib
import io
import itertools
import json
import runpy
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

from extract import check

HERE = Path(__file__).resolve().parent
MUTANTS = (
    ("client ID as M70 mask ID", "(result[3], 14)", "(result[3], 36)"),
    ("use category cooldown", 'record["cooldown_ms"]', 'record["category_cd_ms"]'),
    ("swap rating masks", '"HASTE", "MASTERY"', '"MASTERY", "HASTE"'),
    ("nearest integer buff", 'D("0.001")', 'D("0.5")'),
    ("drop epsilon", 'D("0.001")', 'D("0")'),
    ("truncate before tripling", "item * fire * 3", "applied(item * fire) * 3"),
    ("keep one Fireblood stack", "item * fire * 3", "item * fire"),
    ("ignore temporary rating", "(v + t)", "v"),
    ("ignore rating multiplier", "(v + t) * D(m)", "(v + t)"),
    ("truncate composite", 'D("0.5")', 'D("0")'),
    ("accept tie at cutoff", "if composite[order[1]] ==", "if composite[order[1]] <"),
    ("reverse selection", "reverse=True", "reverse=False"),
)


def verify(code, mirror, expected):
    for text, value in (("0.1", 1), ("1.99899", 1), ("1.999", 2), ("2.00001", 2)):
        check(code["applied"](Decimal(text)), value, f"round {text}")
    unique = 0
    for ratings in itertools.product(range(4), repeat=4):
        # Independent oracle enumerates every non-increasing permutation.
        pairs = {
            tuple(sorted(p[:2]))
            for p in itertools.permutations(range(4))
            if all(ratings[i] >= ratings[j] for i, j in zip(p, p[1:]))
        }
        pair = None
        if len(pairs) == 1:
            unique += 1
            pair = list(pairs.pop())
        check(code["pair"](ratings), pair, f"pair {ratings}")
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        code["main"](mirror)
    rows = json.loads(output.getvalue())
    check(rows["levels"][1]["strength"], 89, "level 82 Fireblood")
    check(
        [p["unique_pair"] for p in rows["probes"]],
        [["crit", "haste"], ["crit", "mastery"], None, ["crit", "haste"], None],
        "probes",
    )
    check(output.getvalue().encode() == expected, True, "frozen report")
    return unique


def main(mirror):
    expected = (HERE / "report.json").read_bytes()
    source = (HERE / "extract.py").read_text()
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / HERE.name / "extract.py"
        target.parent.mkdir()
        (Path(tmp) / "racial-windows").symlink_to(HERE.parent / "racial-windows")
        for name, old, new in (("baseline", None, None), *MUTANTS):
            if old:
                check(source.count(old), 1, name)
            target.write_text(source if not old else source.replace(old, new))
            # Loading and compilation must succeed before any failure counts.
            code = runpy.run_path(str(target))
            try:
                unique = verify(code, mirror, expected)
            except ValueError as error:
                if not old:
                    raise
                print(name, "KILLED", error)
            else:
                if old:
                    raise AssertionError(f"{name} survived")
                print("baseline MATCH, unique", unique, "ambiguous", 256 - unique)


if __name__ == "__main__":
    main(sys.argv[1])
