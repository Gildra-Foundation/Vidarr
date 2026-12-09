"""Reproduce the measured quiet rotations through the actual loot comparison path."""
import argparse
import json
from pathlib import Path

from auctions import Buyouts
from loot_sources import add_drops,locations
from native_loot import compare
from native_quiet import measurements,MELEE,RANGED
from player_gear import SLOTS
from variants import MarketCatalog,Variant
from verify_dev_gear import require
from verify_native_drops import controls


def verify(database,bundle,folder):
    catalog=MarketCatalog.load(database)
    profiles=dict(controls(bundle,catalog))
    folder.mkdir(exist_ok=True,parents=True)
    errors=[]
    for spec,i,slot in sorted(measurements()):
        player=profiles[spec][3]
        zones=[k for k,z in locations().items() if any(d["id"]==i for d in z["drops"])]
        book=Buyouts([])
        add_drops(book,zones,player.faction)
        index=next(j for j in player.eligible_slots(catalog.items[i]) if j=={"main_hand":14,"off_hand":15,"ranged":16}[slot])
        path=folder/f"{i}.json"
        flag="noMeleeAttacks" if i in MELEE else "noRangedAttacks" if i in RANGED else "noIncomingMelee"
        try:
            require(Variant(i) in book.drops,"Missing source")
            result=compare(bundle,spec,player,book,[dict(slot=SLOTS[index],item={"id":i})],verify=True)
            require(result[flag] and result["changes"]=={slot:i} and result["iterations"]==750
                    and result["unmodeledUtilitySpells"]==[e["buffId"] for e in catalog.items[i]["itemEffects"]],
                    "Different comparison")
            path.write_text(json.dumps(result,indent=2)+"\n")
            print("PASS",spec,i,result["gain"],flush=True)
        except (ValueError,RuntimeError,AssertionError) as exc:
            errors.append(i)
            print("ERROR",spec,i,str(exc)[:155],flush=True)
    require(not errors,f"Failed comparisons: {errors}")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ("database","bundle","folder"):
        parser.add_argument("--"+key,type=Path,required=True)
    verify(**vars(parser.parse_args()))
