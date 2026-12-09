"""Measure the two December effect registrations in complete fixed-slot loot pools."""
import argparse
import json
from pathlib import Path
from statistics import mean

from calibrate import digest, paired
from inventory import WOWSIMS
from market_search import domains
from player_gear import Worn
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_armor_swaps import control
from verify_december_effects import RATES
from verify_dev_gear import require
from verify_ironweave_ranking import inputs

ZONES = {"stratholme":13408,"scholomance":14576}
SPECS = ("rogue-combat","warrior-fury","paladin-retribution")


def body(case):
    spec,zone = case
    profile = control(spec,14)
    pack = profile["raid"]["parties"][0]["players"][0]["equipment"]["items"]
    pack[14] = {"id":7687 if spec=="paladin-retribution" else 6220}
    return dict(profile=profile,source="loot",mode="full",slots=[14],locations=[zone])


def measure(database,bundle,folder,spec):
    catalog = MarketCatalog.load(database)
    require((bundle/"WOWSIMS-REVISION").read_text().strip()==WOWSIMS,"Unexpected version")
    with Reference(bundle/"score") as direct, Reference(bundle/"score-pair") as updated:
        for zone,ident in ZONES.items():
            player,book = inputs((spec,zone),catalog,body)
            gear = player.original
            require(player.valid(gear) and not any(v.base in RATES for v in gear),"Wrong baseline")
            base = player.fight(direct,gear)
            require(len(base)==750 and min(base)>0 and base==player.fight(updated,gear),"Changed baseline")
            rows,rejected = [],[]
            for option in domains(player,book,[14],0)[14]:
                if option==gear[14]:
                    continue
                trial = gear[:14]+(option,)+gear[15:]
                if not player.valid(trial) or player.receipt(trial,book,0) is None:
                    rejected.append(option.base)
                    continue
                require(not option.suffix and player.receipt(trial,book,0)==(0,()),"Unexpected cost")
                a = player.fight(direct,trial)
                b = player.fight(updated,trial)
                require(len(a)==len(b)==750 and min(a+b)>0 and (a!=b)==(option.base==ident),"Unexpected difference")
                def result(values):
                    return dict(scores=digest(values),dps=mean(values),**paired(base,values,1))
                rows.append(dict(id=option.base,release=result(a),isolated=result(b),effect=paired(a,b,1)))
                print(spec,zone,option.base,mean(a),mean(b),flush=True)
            require({r["id"] for r in rows}=={v.base for v in book.drops if
                    14 in player.eligible_slots(catalog.items[v.base]) and
                    player.valid(gear[:14]+(Worn(v.base,v.suffix),)+gear[15:])},"Incomplete domain")
            require(any(r["id"]==ident for r in rows),"Missing effect")
            ranks = {}
            for mode in ("release","isolated"):
                winners = [r for r in rows if r[mode]["dpsPerUnit"]>1.96*r[mode]["standardError"]]
                ranks[mode] = [r["id"] for r in sorted(winners,key=lambda r:-r[mode]["dps"])]
            result = dict(spec=spec,zone=zone,base=digest(base),baseline=mean(base),rows=rows,
                          rejected=rejected,ranks=ranks,held=gear[15].base)
            (folder/f"{spec}-{zone}.json").write_text(json.dumps(result,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--spec",choices=SPECS,required=True)
    measure(**vars(parser.parse_args()))
