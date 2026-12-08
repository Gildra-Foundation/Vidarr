"""Re-run the guarded public comparison path for every measured HP5 combination."""
import argparse
import json
from pathlib import Path

from auctions import Buyouts
from loot_sources import add_drops, locations
from native_loot import NATIVE_SLOTS, compare
from native_regen import measurements
from player_gear import SLOTS
from variants import MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls


def replay(database, bundle, report):
    catalog = MarketCatalog.load(database)
    profiles = dict(controls(bundle, catalog))
    rows = []
    for spec, ident, slot in measurements():
        engine, profile, _, player = profiles[spec]
        book = Buyouts([])
        add_drops(book, list(locations()), player.faction)
        swap = dict(slot=SLOTS[NATIVE_SLOTS.index(slot)], item={"id":ident})
        try:
            result = compare(bundle,spec,player,book,[swap])
        except ValueError as exc:
            result = {"declined":str(exc)}
        else:
            require(result["unmodeledHealthPer5"] == catalog.items[ident]["scalingOptions"]["0"]["hp5"]
                    and result["changes"] == {slot:ident}, "Different HP5 or placement")
        rows.append(dict(spec=spec, race=profile["race"], id=ident, slot=slot, result=result))
        print(spec, ident, slot, result.get("declined",result.get("gain")), flush=True)
    report.write_text(json.dumps(rows, indent=2)+"\n")
    require(not any("declined" in r["result"] for r in rows), "Review excluded combinations")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database", "bundle", "report"):
        parser.add_argument("--"+key, type=Path, required=True)
    replay(**vars(parser.parse_args()))
