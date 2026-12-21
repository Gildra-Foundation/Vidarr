"""Replay each measured placement through the real native comparison entry point."""
import argparse
import json
from pathlib import Path

from auctions import Buyouts
from loot_sources import add_drops, locations
from market_jobs import import_request
from native_loot import compare, NATIVE_SLOTS
from native_skills import measurements
from player_gear import PlayerGear, SLOTS
from variants import MarketCatalog
from verify_armor_swaps import control
from verify_dev_gear import require
from verify_native_drops import controls


def verify(bundle,database,report):
    catalog = MarketCatalog.load(database)
    presets = dict(controls(bundle,catalog))
    proof = []
    for spec,ident,slot in sorted(measurements()):
        index = NATIVE_SLOTS.index(slot)
        empty = slot!="main_hand"
        player = PlayerGear(import_request(control(spec,index)),catalog) if empty else presets[spec][3]
        require(player.valid(player.original),"Invalid starting gear")
        book = Buyouts([])
        zones = [name for name,zone in locations().items() if any(d["id"]==ident for d in zone["drops"])]
        require(len(zones)==1,"Changed source")
        add_drops(book,zones,player.faction)
        swap = dict(slot=SLOTS[index], item={"id":ident})
        print(spec,ident,slot,flush=True)
        result = compare(bundle,spec,player,book,[swap],empty=empty)
        require(result["changes"]=={slot:ident} and result["preset"]==spec and result["iterations"]==750
                and result["emptySlots"]==([slot] if empty else [])
                and abs(result["dps"]-result["baseline"]-result["gain"])<1e-8,"Wrong placement")
        proof.append(result)
    report.write_text(json.dumps(proof,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    verify(**vars(parser.parse_args()))
