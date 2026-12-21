"""Re-run the guarded public comparison path for every measured HP5 combination."""
import argparse
import json
from pathlib import Path

from auctions import Buyouts
from loot_sources import add_drops, locations
from native_loot import NATIVE_SLOTS, compare, validate_set_change
from native_regen import measurements
from player_gear import SLOTS, PlayerGear
from verify_armor_swaps import control
from variants import MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls


def blocked(player, slot, ident):
    original = dict(zip(NATIVE_SLOTS, (i.base for i in player.original), strict=True))
    try:
        validate_set_change(player.catalog, original, {slot:ident})
    except ValueError as exc:
        if str(exc) not in ("Unverified set definition or equipment", "Set bonus cannot be excluded"):
            raise
        return str(exc)


def validate(rows, profiles, empty_sets):
    actual = {(r["spec"],r["id"],r["slot"]):r["result"].get("declined") for r in rows}
    expected = {}
    for spec, ident, slot in measurements():
        refusal = blocked(profiles[spec][-1], slot, ident)
        if not empty_sets or refusal:
            expected[spec,ident,slot] = None if empty_sets else refusal
    require(len(rows) == len(actual) == (20 if empty_sets else 109) and actual == expected,
            "Unexpected placement or missing set protection")


def replay(database, bundle, report, empty_sets, check_existing):
    catalog = MarketCatalog.load(database)
    profiles = dict(controls(bundle, catalog))
    if check_existing:
        return validate(json.loads(report.read_bytes()), profiles, empty_sets)
    rows = []
    for spec, ident, slot in measurements():
        _, profile, _, player = profiles[spec]
        if empty_sets:
            if not blocked(player, slot, ident):
                continue
            player = PlayerGear(control(spec,NATIVE_SLOTS.index(slot)),catalog)
            require(player.valid(player.original), "Illegal empty control")
        book = Buyouts([])
        add_drops(book, list(locations()), player.faction)
        swap = dict(slot=SLOTS[NATIVE_SLOTS.index(slot)], item={"id":ident})
        try:
            result = compare(bundle,spec,player,book,[swap],empty=empty_sets)
        except ValueError as exc:
            result = {"declined":str(exc)}
        else:
            require(result["unmodeledHealthPer5"] == catalog.items[ident]["scalingOptions"]["0"]["hp5"]
                    and result["changes"] == {slot:ident}, "Different HP5 or placement")
        rows.append(dict(spec=spec, race=profile["race"], id=ident, slot=slot, result=result))
        print(spec, ident, slot, result.get("declined",result.get("gain")), flush=True)
    report.write_text(json.dumps(rows, indent=2)+"\n")
    validate(rows, profiles, empty_sets)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database", "bundle", "report"):
        parser.add_argument("--"+key, type=Path, required=True)
    parser.add_argument("--empty-sets", action="store_true")
    parser.add_argument("--check-existing", action="store_true")
    replay(**vars(parser.parse_args()))
