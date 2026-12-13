"""Replay each relic with a blank twin and audit individual Shock damage by seed."""
import argparse
import json
from pathlib import Path
from statistics import mean

from auctions import EquipLimits, with_gear
from calibrate import digest, Scorer, paired
from native_loot import catalog_data, validate_set_change
from native_relics import ITEMS, project, TOTEM
from variants import MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls


def measure(database,bundle,probe,folder):
    catalog = MarketCatalog.load(database)
    examples = dict(controls(bundle,catalog))
    rows = []
    for i,(spec,kind,_) in ITEMS.items():
        engine,profile,original,player = examples[spec]
        profile.update(iterations=750,duration=120,seed=3241701)
        row = project(catalog,i,spec,engine)
        blank = {k:v for k,v in row.items() if k!="foreverShock"}
        gear = validate_set_change(catalog,original,{"relic":i})
        require(not gear.get("ranged") and EquipLimits(catalog.items).valid(gear)
                and 16 in player.eligible_slots(catalog.items[i]),"Invalid relic")
        gear["relic"] = row["id"]
        trial = with_gear(engine,profile,gear)
        empty = with_gear(engine,profile,original|dict(relic=0))
        def evaluate(item):
            with (catalog_data(bundle,engine,{i},[item]) as data,
                  Scorer(bundle,data) as direct,Scorer(probe,data) as counter):
                result = direct.score(engine,trial)
                observed = counter.score(engine,trial)
                state = observed.pop("placement")
                shock = observed.pop("shock",[])
                require(observed==result and len(result["scores"])==750 and min(result["scores"])>0
                        and (state==gear if engine=="paladin" else
                             state["ids"]==[v for v in gear.values() if v]),"Different placement")
                return result,shock,direct.score(engine,empty)["scores"]
        full,modified,base = evaluate(row)
        plain,normal,control = evaluate(blank)
        require(base==control==plain["scores"],"Unexpected control")
        result = dict(id=i,spec=spec,trial=digest(trial),row=digest(row),full=digest(full),
                      empty=digest(base),**paired(base,full["scores"],1))
        if i==TOTEM:
            require(len(normal)==len(modified)==750,"Missing spell samples")
            tests = []
            for a,b,x,y in zip(base,full["scores"],normal,modified,strict=True):
                require(len(x)==len(y)==3 and all(abs(v*1.02-w)<1e-8 for v,w in zip(x,y))
                        and abs(b-a-0.02*sum(x))<1e-8,"Damage outside Shock spells")
                tests.append([a,b,x,y])
            require(result["dpsPerUnit"]>3*result["standardError"]>0,"No active Shock")
            result["shockDps"] = list(map(mean,zip(*normal)))
            (folder/"shocks.json").write_text(json.dumps(tests)+"\n")
        else:
            require(full==plain and full["scores"]==base,"Unexpected DPS change")
        rows.append(result)
        print(i,result["dpsPerUnit"],result.get("shockDps"),flush=True)
    (folder/"native.json").write_text(json.dumps(rows,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","probe","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    measure(**vars(parser.parse_args()))
