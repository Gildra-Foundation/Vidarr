"""Recheck one previously discordant spec and slot per item on a new 750-pair series."""
import argparse
from copy import deepcopy
import csv
import hashlib
import json
from pathlib import Path
from statistics import mean

from auctions import EquipLimits, with_gear
from calibrate import digest, paired, Scorer
from inventory import FOREVERSIMS, WOWSIMS
from native_justice import PATCH
from native_loot import catalog_data, NATIVE_SLOTS
from reference_calibrate import Reference
from variants import CATALOG_SHA256, MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls
from verify_remaining_effects import placements, pool

SHARED = "dd7aa2bb0b948633b0e23afb8f7003f80eeae3c7cb1e0ce89b4fb97c406196a8"
SUMMARY = "81648916acbef1c3dfce1a11e286cbd716591ee68953eddfaeaf93bf2c1e09f5"
SEED = 17341007
COUNT = 750


def select(screen):
    raw = (screen/"shared.csv").read_bytes()
    meta = (screen/"summary.json").read_bytes()
    require(hashlib.sha256(raw).hexdigest()==SHARED and hashlib.sha256(meta).hexdigest()==SUMMARY,
            "Unexpected screening data")
    ids = json.loads(meta)["changedInOne"]
    rows = list(csv.reader(raw.decode("utf-8-sig").splitlines(),delimiter=";"))[1:]
    selected = {}
    for ident in ids:
        # Maximize the initial number of changed pairs. CSV order resolves ties.
        row = max((r for r in rows if int(r[0])==ident and r[7]=="1"),key=lambda r:int(r[5])+int(r[6]))
        selected[ident] = (row[2],row[3])
    require(len(selected)==22,"Incomplete selection")
    return selected


def comparison(plain,full):
    require(len(plain)==len(full)==COUNT and min(plain+full)>0,"Invalid scores")
    return dict(full=digest(full),stripped=digest(plain),mean=mean(full),**paired(plain,full,1))


def primary(catalog,selected,bundle,seed=SEED):
    require((bundle/"WOWSIMS-REVISION").read_text().strip()==WOWSIMS,"Unexpected WoWSims")
    with Reference(bundle/"score") as direct,Reference(bundle/"score-effect") as probe:
        for info,q in placements(catalog,selected):
            spec,ident,index = info["spec"],info["id"],info["slot"]
            slot = NATIVE_SLOTS[index]
            if selected[ident]!=(spec,slot):
                continue
            require(q is not None,"Illegal primary profile")
            q["simOptions"] = dict(iterations=COUNT,randomSeed=str(seed),useLabeledRands=True)
            full = direct.score(q)
            require(full==probe.score(q),"Probe changed original scores")
            clone = deepcopy(q)
            clone["raid"]["parties"][0]["players"][0]["equipment"]["items"][index]["id"] += 82000000
            yield dict(id=ident,spec=spec,slot=slot,request=digest(q),clear=info["clear"],
                       **comparison(probe.score(clone),full))


def native(catalog,selected,bundle,diagnostic,seed=SEED):
    for folder in (bundle,diagnostic):
        require((folder/"FOREVERSIMS-REVISION").read_text().strip()==FOREVERSIMS,"Unknown native build")
    require((bundle/"JUSTICE-REVISION").read_text().strip()==PATCH,"Wrong native patch")
    items = json.loads((bundle/"data/items.json").read_bytes())["items"]
    present = {i["id"]:i for i in items if i["id"] in selected}
    require(present.keys()==selected.keys(),"Incomplete native catalog")
    presets = dict(controls(bundle,catalog))
    with Scorer(bundle) as direct,Scorer(diagnostic,bundle/"data") as probe:
        for ident,(spec,slot) in selected.items():
            engine,profile,original,player = presets[spec]
            item = present[ident]
            require(ident not in original.values() and slot in item["equipSlots"]
                    and NATIVE_SLOTS.index(slot) in player.eligible_slots(catalog.items[ident]),"Invalid slot")
            gear = original | {slot:ident}
            clear = slot=="main_hand" and catalog.items[ident].get("handType")==4 and bool(gear.get("off_hand"))
            if clear:
                gear["off_hand"] = 0
            require(EquipLimits(catalog.items).valid(gear),"Illegal native gear")
            trial = with_gear(engine,profile | dict(iterations=COUNT,seed=seed,duration=120),gear)
            actual = direct.score(engine,trial)
            check = probe.score(engine,trial)
            state = check.pop("placement")
            starts,attempts = check.pop("starts"),check.pop("attempts")
            require(check==actual and (state==gear if engine=="paladin" else
                    state["ids"]==[i for i in gear.values() if i]),"Different replay or equipment")
            with catalog_data(bundle,"spec",{ident},[item | dict(effects=[])]) as data,Scorer(bundle,data) as other:
                changed = other.score(engine,trial)
            yield dict(id=ident,spec=spec,slot=slot,trial=digest(trial),clear=clear,starts=starts,attempts=attempts,
                       nativeItem=digest(item),effects=item.get("effects"),statsChanged=actual["stats"]!=changed["stats"],
                       unresolvedChanged=actual.get("unresolved")!=changed.get("unresolved"),
                       **comparison(changed["scores"],actual["scores"]))


def run(database,screen,bundle,diagnostic,report):
    catalog = MarketCatalog.load(database)
    selected = select(screen)
    sources = pool(screen/"remaining.csv",catalog)
    records = native(catalog,selected,bundle,diagnostic) if diagnostic else primary(catalog,selected,bundle)
    seen = set()
    with report.open("x") as stream:
        for r in records:
            ident = r["id"]
            require(ident not in seen and selected[ident]==(r["spec"],r["slot"]),"Wrong trial")
            seen.add(ident)
            row = r | dict(item=digest(catalog.items[ident]),sources=sources[ident],iterations=COUNT,
                           seed=SEED,revision=FOREVERSIMS if diagnostic else WOWSIMS,catalog=CATALOG_SHA256)
            stream.write(json.dumps(row,separators=(",",":"),allow_nan=False)+"\n")
            stream.flush()
            print(ident,r["identicalFights"],r["dpsPerUnit"],flush=True)
    require(seen==selected.keys(),"Missing results")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","screen","bundle","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--diagnostic",type=Path)
    run(**vars(parser.parse_args()))
