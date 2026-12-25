"""Cross-check conditional set events against an explicit level-90 timeline."""

from collections import Counter, defaultdict
import argparse
import csv
import math
from pathlib import Path
from .market_set_projection import receipts
from .market_equipment import ROOT


def check(gained, line, known, prior):
    n, missing, speed, strength, holy, runic, *unknown = line.split()
    ids = set(gained)
    ready = ids & known
    if not (
        int(n) == len(ready)
        and len(unknown) == int(missing) == prior - len(ready)
        and set(map(int, unknown)) == ids & {100956}
    ):
        raise ValueError("unaccounted set event")
    expected = (
        1.6 if 92711 in ids else 1.0,
        131.0804863 * 0.2925 if 131633 in ids else 0.0,
        1.0 if 31829 in ids else 0.0,
        15.0 if 61257 in ids else 0.0,
    )
    if any(
        not math.isclose(x, float(y), abs_tol=1e-8, rel_tol=0.0)
        for x, y in zip(expected, (speed, strength, holy, runic), strict=True)
    ):
        raise ValueError("event timeline drift")
    return ready, bool(unknown)


def report(source, previous, answers, output):
    with (ROOT / "docs/gildra-engine/market-events-m65.csv").open() as f:
        known = {int(r["spell"]) for r in csv.DictReader(f)}
    groups = defaultdict(Counter)
    with previous.open() as base, answers.open() as f:
        for r, old, line in zip(receipts(source), base, f, strict=True):
            prior = int(old.split()[1])
            ready, unknown = check(r["gained"], line, known, prior)
            groups[r["name"].split(".")[1]].update(
                receipts=1,
                metadata_only=int(bool(r.get("metadataOnly"))),
                previous_unknown=int(prior > 0),
                with_events=int(bool(ready)),
                unknown=int(unknown),
                **{str(k): 1 for k in ready}
            )
    total = sum(groups.values(), Counter())
    if (
        total["receipts"] != 58944
        or total["previous_unknown"] != 1971
        or len(groups) != 40
    ):
        raise ValueError("incomplete sample")
    with output.open("w") as f:
        w = csv.writer(f, lineterminator="\n")
        columns = [
            "receipts",
            "metadata_only",
            "previous_unknown",
            "with_events",
            "unknown",
            *map(str, sorted(known)),
        ]
        w.writerow(["spec", *columns])
        for spec, c in sorted(groups.items()):
            w.writerow([spec, *(c[k] for k in columns)])
    print(total)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("source", "previous", "answers", "output"):
        p.add_argument(arg, type=Path)
    report(**vars(p.parse_args()))
