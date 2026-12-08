"""Replay full item rows and independent native probes for creature-specific effects."""
import argparse
from copy import copy, deepcopy
import json
from pathlib import Path
from statistics import mean

from auctions import EquipLimits, with_gear
from calibrate import Scorer, SLOTS, digest
from inventory import FOREVERSIMS
from market_stats import market_components
from native_loot import NATIVE_SLOTS, combat_data, engine_id
from native_mobs import targeted
from variants import CATALOG_SHA256, MarketCatalog, Variant
from verify_dev_gear import require
from verify_mob_effects import candidates
from verify_native_drops import controls, neutral_data


def verify(native,database,report):
    catalog=MarketCatalog.load(database)
    limits=EquipLimits(catalog.items)
    rows=[]
    for spec,(engine,profile,original,player) in controls(native,catalog):
        if spec.endswith("-orc-control"):
            continue
        profile.update(iterations=750,seed=3241701,duration=120)
        require(not any(catalog.items[i].get("mobTypes") for i in original.values() if i),"Native gear also conditional")
        if engine=="paladin":
            neutral=targeted(profile,engine,3)
            neutral["encounter"]["boss_type"]="none"
            with Scorer(native) as control:
                require(control.score(engine,neutral)==control.score(engine,profile),"Changed paladin preset")
        for ident,routes in candidates(catalog):
            item=catalog.items[ident]
            bonus,=item["scalingOptions"]["0"]["mobTypeStats"]
            creature,=item["mobTypes"]
            for index in player.eligible_slots(item):
                slot=NATIVE_SLOTS[index]
                require(ident not in original.values() and limits.valid(original|{slot:ident}),"Invalid loadout")
                mapped=engine_id(engine,ident)
                base=market_components(catalog.raw_stats(Variant(ident)),engine)
                # Independent conversion for the two observed channels. Shared
                # native attack power already contributes to ranged attacks.
                extra=bonus["stats"]
                if set(extra)=={"14","15"} and extra["14"]==extra["15"]:
                    increment={"attackPower":extra["14"]}
                    if engine=="paladin":
                        increment["rangedAttackPower"]=extra["15"]
                elif set(extra)=={"5"}:
                    increment={"spellPower":extra["5"]}
                    if engine=="spec":
                        increment["spellDamageOnly"]=extra["5"]
                else:
                    raise ValueError("Unexpected conditional stat vector")
                for target in (3,creature):
                    expected=base.copy()
                    converted=copy(catalog)
                    converted.items=dict(catalog.items)
                    entry=converted.items[ident]=deepcopy(item)
                    entry.pop("mobTypes")
                    scaling=entry["scalingOptions"]["0"]
                    scaling.pop("mobTypeStats")
                    if target==creature:
                        for k,v in extra.items():
                            scaling["stats"][k]=scaling["stats"].get(k,0)+v
                        for k,v in increment.items():
                            expected[k]=expected.get(k,0)+v
                    expected={k:v for k,v in expected.items() if v}
                    equipped=with_gear(engine,targeted(profile,engine,target),original|{slot:mapped})
                    with combat_data(native,engine,converted,{ident}) as data, neutral_data(data,{mapped}) as blank, \
                            Scorer(native,data) as direct, Scorer(native,blank) as probe:
                        record=next(x for x in json.loads((data/"items.json").read_bytes())["items"] if x["id"]==mapped)
                        require(record["stats"]==expected,f"Different vector for {spec} {ident} {target}: {record['stats']} vs {expected}")
                        actual=direct.score(engine,equipped)
                        replay=probe.score(engine,equipped,dict(slot=slot if engine=="paladin" else SLOTS[slot],changes=expected))
                        require(actual==replay and all(n>0 for n in actual["scores"]),"Native stat probe differs")
                        rows.append(dict(spec=spec,id=ident,slot=slot,creature=target,active=target==creature,
                            routes=routes,stats=expected,dps=mean(actual["scores"]),direct=digest(actual),probe=digest(replay)))
        print(spec,len(rows),flush=True)
    require(len(rows)==132,"Missing creature controls")
    report.write_text(json.dumps(dict(native=FOREVERSIMS,catalog=CATALOG_SHA256,iterations=750,seed=3241701,
        rows=rows),indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for flag in ("native","database","report"):
        parser.add_argument("--"+flag,type=Path,required=True)
    verify(**vars(parser.parse_args()))
