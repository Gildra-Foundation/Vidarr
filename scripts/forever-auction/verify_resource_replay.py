"""Replay occupied preset swaps without treating them as empty-slot winners."""
import argparse
from copy import copy, deepcopy
import json
from pathlib import Path

from native_conditional_events import RESOURCE
from native_loot import compare
from player_gear import SLOTS
from variants import MarketCatalog
from verify_dev_gear import require
from verify_ironweave_ranking import inputs
from verify_rod_pool import body, CASES, SPECS


def replay(database,bundle,report):
    catalog = MarketCatalog.load(database)
    results = {}
    for key,(spec,i,index) in CASES.items():
        player,book = inputs(key,catalog,body)
        swap = [dict(slot=SLOTS[index],item={"id":i})]
        if spec in SPECS[-2:]:
            result = compare(bundle,spec,player,book,swap,verify=True)
            require(result["unmodeledUtilitySpells"]==[RESOURCE[i]] and not result.get("noMeleeAttacks")
                    and bool(result.get("noIncomingMelee"))==(i==273827),"Missing limitations")
            results[key] = result
            print(key,result["gain"],flush=True)
            checks = ("tank","swing","profile")
        else:
            checks = ("mana",)
        for check in checks:
            altered = deepcopy(player.request)
            if check=="tank":
                altered["raid"]["tanks"] = [dict(type="Player",index=0)]
            elif check=="swing":
                altered["encounter"]["targets"][0]["swingSpeed"] = 2.5
            other = copy(player)
            other.request = altered
            try:
                compare(bundle,spec,other,book,swap,seed=1 if check=="profile" else 3241701)
            except ValueError:
                continue
            raise ValueError(f"{key} accepted {check}")
    require(len(results)==6,"Missing resource comparisons")
    report.write_text(json.dumps(results,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    replay(**vars(parser.parse_args()))
