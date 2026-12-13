"""Reconcile landed spell rolls and additive damage on the three measured caster profiles."""
import argparse
from copy import copy,deepcopy
import json
from pathlib import Path
from statistics import mean

from auctions import with_gear
from calibrate import digest,Scorer
from native_hands import translate
from native_loot import catalog_data,passive_row,validate_set_change
from native_mobs import targeted
from variants import MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls

from native_cast_items import MARKERS,TIMED,project


def measure(database,bundle,probe,folder):
    catalog=MarketCatalog.load(database)
    profiles=dict(controls(bundle,catalog))
    trials=[]
    for i in sorted(MARKERS.keys()-TIMED.keys()-{273840}):
        ref=json.loads((folder/"ref"/f"{i}.json").read_bytes())
        naked=json.loads((folder/"native"/f"{i}.json").read_bytes())
        spec,slot=ref["spec"],ref["slot"]
        engine,profile,original,player=profiles[spec]
        profile.update(iterations=750,duration=120,seed=3241701)
        if i==22268:
            original=original|{slot:0}
            profile=targeted(profile,engine,3)
        gear=validate_set_change(catalog,original,{slot:i})
        trial=with_gear(engine,profile,gear)
        row=project(catalog,i,spec,slot,gear)
        require(naked["trial"]==digest(trial) and naked["row"]==digest(row|dict(effects=[]))
                and ref["primary"]!=ref["stripped"] and naked["item"]==ref["item"]==digest(catalog.items[i]),
                "Invalid control")
        with catalog_data(bundle,engine,{i},[row]) as data,Scorer(probe,data) as counter:
            observed=counter.score(engine,trial)
            require(not any(any(x) for x in observed.pop("timed")),"Crossed counters")
            rolls=observed.pop("caster")
            require(observed.pop("starts")==750 and observed.pop("attempts")==0 and
                    observed.pop("placement")["ids"]==[v for v in gear.values() if v],"Wrong caster equipment")
            if bundle!=probe:
                with Scorer(bundle,data) as direct:
                    require(direct.score(engine,trial)==observed,"Diagnostic changed results")
        require(len(rolls)==len(observed["scores"])==750 and digest(observed)!=naked["after"],"Inactive effect")
        expected=actual=total=damage=0
        for meter,fire,shadow in rolls:
            require(meter and meter["casts"]>0 and 0<=meter["hits"]<=meter["casts"],"Invalid opportunity count")
            total+=meter["casts"]
            expected+=meter["threat"]
            actual+=meter["hits"]
            proc=fire if i==11750 else shadow
            if i==22268:
                require(fire is None and shadow is None and abs(meter["threat"]-.08*meter["casts"])<1e-8,"Wrong emblem")
            else:
                require((shadow if i==11750 else fire) is None and
                        (proc or {}).get("casts",0)==meter["hits"],"Wrong activation count")
                if proc:
                    require(proc["hits"]+proc["misses"]==proc["casts"] and proc["crits"]<=proc["hits"],
                            "Invalid proc hit table")
                    damage+=proc["damage"]
        require(expected>0 and abs(actual-expected)<5*expected**.5 and (i==22268 or damage>0),"Proc drift")
        delta=mean(observed["scores"])-naked["dps"]
        print(i,expected,actual,damage,delta,ref["dpsPerUnit"],flush=True)
        trials.append(dict(id=i,spec=spec,slot=slot,trial=digest(trial),item=ref["item"],row=digest(row),after=digest(observed),
                           total=total,expected=expected,actual=actual,damage=damage,delta=delta,rolls=rolls))
    (folder/("casters.json" if bundle!=probe else "meter.json")).write_text(json.dumps(trials)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ("database","bundle","probe","folder"):
        parser.add_argument("--"+key,type=Path,required=True)
    measure(**vars(parser.parse_args()))
