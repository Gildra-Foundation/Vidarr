"""One real necklace substitution per usable gear profile."""

from pathlib import Path
import tempfile
import csv
from concurrent.futures import ThreadPoolExecutor
import stock_items as t

NECK = "ribbon_of_coiled_malice,id=249337,ilevel=289"
ITEMS = Path("data/stock_necks.tsv")
CHECKS = Path("tests/stock_swaps.tsv")


def collect(sim, root):
    with t.CACHE.open() as f:
        version = f.readline()
        reader = csv.DictReader(f, delimiter="\t")
        records = list(reader)
    blocked = {r["profile"] for r in records if r["tuning_known"] == "0"}
    names = {r["profile"] for r in records} - blocked
    with tempfile.TemporaryDirectory() as tmp:
        paths = sorted((Path(root) / "profiles").glob("MID[12]/*.simc")) + t.additional(
            root, tmp
        )
        folder = Path(tmp) / "swaps"
        folder.mkdir()

        def run(path):
            rows = path.read_text().splitlines()
            dest = folder / path.name
            dest.write_text(
                "\n".join("neck=" + NECK if s.startswith("neck=") else s for s in rows)
                + "\n"
            )
            items, total = t.probe(sim, dest)
            (neck,) = [r for r in items if r[2] == "neck"]
            if neck[15] != NECK or not neck[10] or neck[8]:
                raise ValueError(neck)
            return neck, total

        checks = []
        necks = {}
        with ThreadPoolExecutor(4) as pool:
            for row, control in pool.map(run, [p for p in paths if p.stem in names]):
                if necks.setdefault(row[1], row[1:]) != row[1:]:
                    raise ValueError("Inconsistent replacement")
                checks.append(control)
    if {r[0] for r in checks} != names or len(necks) != 40:
        raise ValueError("Incomplete swap validation")
    for path, fields, rows in [
        (ITEMS, reader.fieldnames[1:], necks.values()),
        (CHECKS, ["profile", "spec", *t.FIELDS], checks),
    ]:
        with path.open("w") as out:
            out.write(version)
            writer = csv.writer(out, delimiter="\t", lineterminator="\n")
            writer.writerow(fields)
            writer.writerows(rows)


if __name__ == "__main__":
    import sys

    collect(*sys.argv[1:])
