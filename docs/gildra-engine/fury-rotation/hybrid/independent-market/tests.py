"""Count the real Cargo suites and executable mutations, including controls."""

import csv
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
suite = runpy.run_path(str(HERE.parent / "level-summary/check.py"))
require = suite["require"]
CRATES = (
    ("retail-formulas", 37, 749, 0, 0),
    ("retail-market", 10, 78, 1, 0),
    ("census", 1, 1, 0, 58),
)


def validate(rows):
    for name, count, ok, ignored, filtered in CRATES:
        group = [r for r in rows if r[0] == name]
        require(len(group) == len(set(r[1] for r in group)) == count, name)
        require(
            [sum(int(r[k]) for r in group) for k in range(2, 7)]
            == [ok, 0, ignored, 0, filtered],
            name,
        )
    require(len(rows) == sum(r[1] for r in CRATES), "suite count")


def main():
    if len(sys.argv) > 1:
        rows = [
            row
            for (name, *_), log in zip(CRATES, sys.argv[1:], strict=True)
            for row in suite["counts"](name, Path(log))
        ]
        validate(rows)
        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow(suite["FIELDS"])
        writer.writerows(rows)
        return
    with (HERE / "tests.csv").open() as stream:
        reader = csv.reader(stream)
        require(next(reader) == suite["FIELDS"], "fields")
        validate(list(reader))
    print("Release 749 formula tests, 78 market tests, 1 separate census")
    total = 0
    for name, edits, tests in [
        ("independent-profile", 20, 11),
        ("market-identities", 15, 4),
        ("independent-bounds", 16, 11),
        ("independent-gear", 14, 3),
        ("independent-market", 12, 4),
    ]:
        with (HERE.parent / name / "mutations.csv").open() as stream:
            results = list(csv.DictReader(stream))
        total += suite["campaign"](results, edits, tests)
        print(name, edits, "caught")
    print("Rust mutants", total)


if __name__ == "__main__":
    main()
