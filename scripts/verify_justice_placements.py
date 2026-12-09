"""Reissue all corrected single-item comparisons through the production eligibility checks."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent / "forever-auction"))
from auctions import Buyouts
from loot_sources import add_drops, locations
from native_justice import measurements
from native_loot import NATIVE_SLOTS, compare
from player_gear import SLOTS, PlayerGear
from replay_regen import blocked
from replay_utility import refusal
from variants import MarketCatalog
from verify_armor_swaps import control
from verify_dev_gear import require
from verify_native_drops import controls


def verify(args):
    catalog = MarketCatalog.load(args.database)
    profiles = dict(controls(args.bundle, catalog))
    for spec in args.specs:
        _, _, initial, preset = profiles[spec]
        raw = json.loads((args.results / (spec + ".json")).read_bytes())
        expected = {(r["id"], r["slot"]): r for r in raw if r["id"]}
        require(expected and set(expected) == {(i, slot) for s, i, slot in measurements() if s == spec},
                "Unverified measurement domain")
        book = Buyouts([])
        add_drops(book, list(locations()), preset.faction)
        for (ident, slot), row in expected.items():
            index = NATIVE_SLOTS.index(slot)
            swap = dict(slot=SLOTS[index], item={"id": ident})
            reason = blocked(preset, slot, ident)
            player = preset
            if reason:
                refusal(lambda: compare(args.bundle, spec, preset, book, [swap]), reason)
                player = PlayerGear(control(spec, index), catalog)
                require(player.valid(player.original), "Illegal empty control")
            result = compare(args.bundle, spec, player, book, [swap], empty=bool(reason))
            require(result["changes"] == {slot: ident} and result["emptySlots"] == ([slot] if reason or not initial.get(slot) else [])
                    and result["dps"] == row["newDps"] and (reason or result["baseline"] == raw[0]["newDps"])
                    and abs(result["dps"]-result["baseline"]-result["gain"]) < 1e-8
                    and result["standardError"] >= 0 and result["iterations"] == 750
                    and result["preset"] == spec, "Different corrected result")
            record = dict(spec=spec, slot=slot, id=ident, declined=reason, result=result)
            print(json.dumps(record, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for key in ("bundle", "database", "results"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("specs", nargs="+")
    verify(parser.parse_args())
