"""Replay all measured isolated pieces and reject the same swaps with a companion."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from auctions import Buyouts
from loot_sources import add_drops
from market_jobs import import_request
from native_ironweave import measurements
from native_loot import compare, NATIVE_SLOTS
from player_gear import PlayerGear,SLOTS
from variants import MarketCatalog
from verify_armor_swaps import control
from verify_dev_gear import require


def verify(bundle,database,report):
    catalog = MarketCatalog.load(database)
    rows = []
    for spec,ident,slot in sorted(measurements()):
        index = NATIVE_SLOTS.index(slot)
        profile = import_request(control(spec,index))
        player = PlayerGear(profile,catalog)
        require(player.valid(player.original),"Invalid starting gear")
        book = Buyouts([])
        add_drops(book,["scholomance" if index==8 else "blackrock-spire"],player.faction)
        swap = dict(slot=SLOTS[index], item={"id":ident})
        paired = deepcopy(profile)
        companion,other = (22313,5) if index==0 else (22302,0)
        paired["raid"]["parties"][0]["players"][0]["equipment"]["items"][other] = {"id":companion}
        second = PlayerGear(paired,catalog)
        require(second.valid(second.original),"Illegal pair")
        try:
            compare(bundle,spec,second,book,[swap],empty=True)
        except ValueError as exc:
            require(str(exc)=="Set bonus cannot be excluded","Unexpected pair exclusion")
        else:
            raise ValueError("Isolated control accepted an active set")
        result = compare(bundle,spec,player,book,[swap],empty=True)
        require(result["changes"]=={slot:ident} and result["preset"]==spec and result["iterations"]==750
                and result["emptySlots"]==[slot] and abs(result["dps"]-result["baseline"]-result["gain"])<1e-8,
                "Wrong placement")
        print(spec,ident,slot,result["gain"],flush=True)
        rows.append(dict(companion=companion,rejectedPair=True,native=result))
    report.write_text(json.dumps(rows,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    verify(**vars(parser.parse_args()))
