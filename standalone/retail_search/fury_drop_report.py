"""Cross-check M69 against independent auction IDs, M56 and standalone SimC."""

import argparse
import csv
from pathlib import Path
import math
from .fury_confirm import settings
from .fury_rank import SQUISH_ANSWERS
from .fury_recheck import affected
from .fury_report import write, confirmed
from .fury_screen import SQUISH_BUILD, digest, offers
from .fury_slot_combat import OIL
from .legacy_effect import simulate


def allocations(root):
    current = root / "m69/answers.txt"
    if digest(current) != SQUISH_ANSWERS:
        raise ValueError("unverified allocations")
    controls = {}
    count = 0
    with (root / "m55/requests.txt").open() as requests, (
        root / "m56/answers.txt"
    ).open() as before, current.open() as after:
        for req, old, new in zip(requests, before, after, strict=True):
            if old == new:
                continue
            request, prev, row = req.split(), old.split(), new.split()
            if (
                "10382" not in request[10:]
                or request[:3] != row[:3]
                or prev[:3] != row[:3]
            ):
                raise ValueError("unrelated change")
            count += 1
            if row[0] == "72":
                controls[row[2]] = (int(prev[4]), row)
    if count != 112 or len(controls) != 4:
        raise ValueError("unexpected impact")
    return controls


def verify_stats(row, gear):
    stats = list(map(int, row[11:57]))
    if row[7] == "2":
        for index in (27, 28):
            stats[index] += OIL
        weapon = gear["gildra_weapon"]
        for field, column in zip(
            ("minDamage", "maxDamage", "speedSeconds", "dps"),
            (57, 58, 59, 61),
            strict=True,
        ):
            if not math.isclose(weapon[field], float(row[column]), abs_tol=1e-6):
                raise ValueError("weapon mismatch")
    if (
        gear["unknown_bonus_count"]
        or stats != gear["gildra_applied_stats_v1"]
        or [gear["ilevel"], gear["required_level"], gear["quality"]]
        != list(map(int, row[4:7]))
    ):
        raise ValueError("incorrect stats")


def audit(root, ledger):
    with ledger.open() as source:
        public = {
            (int(r["realm"]), int(r["auction"])): r for r in csv.DictReader(source)
        }
    controls = allocations(root)
    binary = root / "m69/scoped/engine/simc"
    if digest(binary) != SQUISH_BUILD:
        raise ValueError("unverified SimC")
    actors, spec, args = settings(root)
    for command, (realm, key, lot, slot, item, *_) in offers(
        root / "m49/catalog", root / "m62/staged/rust.jsonl"
    ):
        if key not in controls:
            continue
        old, row = controls[key]
        auction, copper, _ = lot
        ref = public[realm, auction]
        if (item, copper, old, int(row[4])) != tuple(
            int(ref[k]) for k in ("item", "copper", "raw_71408", "tsm69587")
        ):
            raise ValueError("auction mismatch")
        case = dict(spec=spec, args=args, changes=[command])
        gear = simulate(binary, actors, case, iterations=5, seed=191009)["gear"][
            slot.lower()
        ]
        if gear["id"] != item:
            raise ValueError("item mismatch")
        verify_stats(row, gear)
        yield command, dict(
            realm=realm,
            auction=auction,
            slot=slot,
            item=item,
            drop=ref["drop"],
            before=old,
            after=row[4],
            copper=copper,
        )


def report(root, ledger):
    checks = confirmed(root / "m69/recheck.jsonl")
    if set(checks) != {()} | set(map(tuple, affected(root))):
        raise ValueError("incomplete corrections")
    previous = confirmed(root / "m66/enchanted.jsonl")
    base = checks[()]["dps"]
    if base != previous[()]["dps"]:
        raise ValueError("baseline changed")
    for cmd, meta in audit(root, ledger):
        row = checks[(cmd,)]
        old = previous.get((cmd,))
        if row["levels"] != [int(meta["after"])]:
            raise ValueError("item level drift")
        yield dict(
            **meta,
            previous_dps=round(old["dps"], 2) if old else "",
            dps=round(row["dps"], 2),
            se=round(row["se"], 2),
            gain_pp=round(100 * (row["dps"] / base - 1), 5)
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=lambda s: Path(s).resolve())
    p.add_argument("docs", type=Path)
    a = p.parse_args()
    rows = list(report(a.root, a.docs / "market-drop-10382.csv"))
    if len(rows) != 6:
        raise ValueError("incomplete controls")
    write(a.docs / "fury-drops-m69.csv", rows)
