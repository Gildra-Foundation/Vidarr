"""Check every approved conversion and reject unmeasured target changes."""

import argparse
import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

from calibrate import digest
from native_hand_controls import (
    PLACEMENT_SLOTS,
    STANDARD_HASH,
    STANDARD_TABLE,
    bind,
    checked_row,
    read_table,
)
from native_loot import engine_id
from native_mobs import TYPES
from variants import MarketCatalog


def verify(data, db):
    catalog = MarketCatalog.load(db)
    standard = read_table(STANDARD_TABLE, STANDARD_HASH)
    names = {v: k for k, v in PLACEMENT_SLOTS.items()}
    supported = {tuple(row) for row in data["accepted"]}
    refused = {tuple(row) for row in data["refused"]}
    states = {tuple(row[:4]) for row in supported | refused}
    assert len(states) == 170 and supported.isdisjoint(refused)
    rejects = 0
    seen = set()
    for spec, ident, slot, target, expected in sorted(supported | refused):
        key = spec, ident, slot, target, expected
        engine, race, gear = standard["controls"][spec]
        swap = {"item": {"id": ident}, "slot": names[slot]}
        player = SimpleNamespace(
            catalog=catalog,
            request={
                "encounter": {"targets": [{"mobType": "MobType" + TYPES[target]}]}
            },
        )
        args = spec, engine, {"race": race}, dict(gear), player, None, [swap]
        original = deepcopy(catalog.items[ident])
        try:
            table = bind(*args)[3]
            row = checked_row(
                table,
                catalog,
                engine,
                spec,
                slot,
                ident,
                engine_id(engine, ident),
                target=target,
            )
        except ValueError as exc:
            assert key in refused and str(exc) == "Unverified creature placement", (
                key,
                exc,
            )
            rejects += 1
            continue
        assert (
            digest(row) == expected
            and key in supported
            and catalog.items[ident] == original
        )
        seen.add(key)
        for other in (None, True, 0, 9, 1 if target != 1 else 3):
            try:
                checked_row(
                    table,
                    catalog,
                    engine,
                    spec,
                    slot,
                    ident,
                    engine_id(engine, ident),
                    target=other,
                )
            except ValueError:
                rejects += 1
            else:
                raise AssertionError((key, other))
        for other in [t for t in TYPES if (spec, ident, slot, t) not in states]:
            player.request["encounter"]["targets"][0]["mobType"] = (
                "MobType" + TYPES[other]
            )
            try:
                bind(*args)
            except ValueError:
                rejects += 1
            else:
                raise AssertionError((key, other))
    assert seen == supported and len(seen) == 155 and rejects == 1410
    print(len(seen), "exact records", rejects, "rejected")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", required=True, type=Path)
    parser.add_argument("--database", required=True, type=Path)
    args = parser.parse_args()
    verify(
        json.loads((args.reports / "conditional-slots.json").read_bytes()),
        args.database,
    )
