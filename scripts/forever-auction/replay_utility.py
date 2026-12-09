"""Replay utility swaps through the public comparison path, including real set guards."""
import argparse
import json
from pathlib import Path

from auctions import Buyouts, with_gear
from loot_sources import add_drops, locations
from native_loot import NATIVE_SLOTS, compare, engine_id
from native_utility import ADDITIONAL, SPELLS, checked_row, measurements
from player_gear import SLOTS, PlayerGear
from replay_regen import blocked
from variants import MarketCatalog
from verify_armor_swaps import control
from verify_dev_gear import require
from verify_native_drops import controls


def refusal(call, message):
    try:
        call()
    except ValueError as exc:
        require(str(exc)==message, str(exc))
    else:
        raise ValueError(f"Missing refusal: {message}")


def scope(database, bundle):
    catalog = MarketCatalog.load(database)
    profiles = dict(controls(bundle,catalog))
    allowed, denied, mutations = [],0,0
    for spec,(engine,profile,original,player) in profiles.items():
        if spec.endswith("-orc-control"):
            continue
        profile.update(iterations=750,duration=120,seed=3241701)
        encounter = player.request["encounter"]
        for ident in SPELLS:
            for slot in NATIVE_SLOTS:
                gear = original | {slot:ident}
                trial = with_gear(engine,profile,original | {slot:engine_id(engine,ident)})
                def check(doc=trial, target=encounter):
                    return checked_row(catalog,spec,engine,gear,slot,doc,target)
                if (spec,ident,slot) not in measurements():
                    refusal(check,"Unverified utility placement")
                    denied += 1
                    continue
                require(slot in check()[0]["equipSlots"],"Different compatible slot")
                allowed.append([spec,ident,slot])
                for change in (dict(seed=3241702),dict(iterations=749),dict(duration=121)):
                    refusal(lambda:check(trial|change),"Unverified utility placement")
                    mutations += 1
                for target in (encounter|{"duration":121},encounter|{"targets":encounter["targets"]*2},
                               encounter|{"targets":[encounter["targets"][0]|{"level":62}]}):
                    refusal(lambda:check(target=target),"Unverified utility encounter")
                    mutations += 1
                item = catalog.items[ident]
                try:
                    for change in (dict(itemEffects=[]),dict(procRate={"rate":1}),dict(setId=-1),
                                   dict(itemEffects=[item["itemEffects"][0]|{"onUse":{}}])):
                        catalog.items[ident] = item | change
                        refusal(check,"Unverified utility placement")
                        mutations += 1
                finally:
                    catalog.items[ident] = item
    require(set(map(tuple,allowed))==set(measurements()) and len(allowed)+denied==9*len(SPELLS)*17,
            "Incomplete placements")
    return dict(allowed=sorted(allowed),denied=denied,mutations=mutations)


def replay(database,bundle,specs,additional=False):
    catalog = MarketCatalog.load(database)
    profiles = dict(controls(bundle,catalog))
    rows = []
    for spec,ident,slot in measurements():
        if additional and ident not in ADDITIONAL:
            continue
        if specs and spec not in specs:
            continue
        _,profile,_,player = profiles[spec]
        index = NATIVE_SLOTS.index(slot)
        book = Buyouts([])
        add_drops(book,list(locations()),player.faction)
        swap = dict(slot=SLOTS[index], item={"id":ident})
        reason = blocked(player,slot,ident)
        if reason:
            refusal(lambda:compare(bundle,spec,player,book,[swap]),reason)
            player = PlayerGear(control(spec,index),catalog)
            require(player.valid(player.original),"Invalid empty control")
        result = compare(bundle,spec,player,book,[swap],empty=bool(reason))
        require(result["unmodeledUtilitySpell"]==SPELLS[ident] and result["changes"]=={slot:ident}
                and result["emptySlots"]==([slot] if reason else []),"Wrong placement")
        rows.append(dict(spec=spec,id=ident,slot=slot,race=profile["race"],declined=reason,result=result))
        print(spec,ident,slot,result["gain"],flush=True)
    return rows


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database","bundle","report"):
        parser.add_argument("--"+key,type=Path,required=True)
    parser.add_argument("--specs",nargs="*")
    parser.add_argument("--scope",action="store_true")
    parser.add_argument("--additional",action="store_true")
    args = parser.parse_args()
    result = scope(args.database,args.bundle) if args.scope else replay(args.database,args.bundle,args.specs,args.additional)
    args.report.write_text(json.dumps(result,indent=2)+"\n")
