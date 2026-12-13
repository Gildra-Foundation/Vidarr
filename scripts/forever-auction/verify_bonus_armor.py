"""Measure whether bonus armor can use the native armor channel on each preset."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import subprocess

from calibrate import COVERAGE, Scorer, SLOTS, preset
from inventory import FOREVERSIMS, WOWSIMS
from market_jobs import demos, import_request
from player_gear import PlayerGear
from reference_calibrate import perturb
from variants import CATALOG_SHA256, MarketCatalog
from verify_dev_gear import require


def read_stats(proc, profile):
    proc.stdin.write(json.dumps(profile,allow_nan=False)+"\n")
    proc.stdin.flush()
    return json.loads(proc.stdout.readline())["final"]


def compare_items(native,catalog,rows):
    """Cross-check the scoped conversion with an edited copy and a raw stat probe."""
    from copy import copy
    from auctions import equipment, with_gear, EquipLimits
    from calibrate import digest
    from market_stats import market_components
    from native_loot import combat_data, engine_id, passive_row
    from variants import Variant
    from verify_native_drops import neutral_data
    bonus=COVERAGE["marketStatIndices"]["StatBonusArmor"]
    armor=COVERAGE["marketStatIndices"]["StatArmor"]
    for spec in sorted(demos()):
        group=[r for r in rows if r["spec"]==spec and r["bonusDelta"]>0 and
               abs(r["bonusDelta"]-r["baseDelta"])<1e-8 and abs(r["baseDelta"]-r["nativeDelta"])<1e-8]
        if not group:
            continue
        engine,profile=preset(native/"data",spec)
        initial=equipment(engine,profile)
        translated=copy(catalog)
        translated.items=dict(catalog.items)
        ids={r["id"] for r in group}
        require(not ids.intersection(initial.values()),"Candidate changes another slot")
        loadouts={}
        for row in group:
            ident,slot=row["id"],row["slot"]
            after=initial|{slot:ident}
            require(EquipLimits(catalog.items).valid(after),"Incompatible native gear")
            loadouts[ident]=list(after.values())
            item=deepcopy(catalog.items[ident])
            stats=item["scalingOptions"]["0"]["stats"]
            amount=stats.pop(str(bonus))
            stats[str(armor)]=stats.get(str(armor),0)+amount
            translated.items[ident]=item
            measured=passive_row(catalog,ident,engine,loadouts[ident],spec=spec,slot=slot)
            require(measured==passive_row(translated,ident,engine,loadouts[ident]),"Incorrect scoped conversion")
        keys={engine_id(engine,i) for i in ids}
        with combat_data(native,engine,translated,ids,loadouts) as data, neutral_data(data,keys) as zero, \
                Scorer(native,data) as direct, Scorer(native,zero) as probe:
            for n,row in enumerate(group):
                slot,ident=row["slot"],row["id"]
                profile.update(iterations=64 if n else 750,seed=3241701,duration=120)
                geared=with_gear(engine,profile,initial|{slot:engine_id(engine,ident)})
                actual=direct.score(engine,geared)
                raw=catalog.raw_stats(Variant(ident))
                amount=raw.pop(bonus)
                vector=market_components(raw,engine)
                vector["armor"]=vector.get("armor",0)+amount
                check=probe.score(engine,geared,dict(slot=slot if engine=="paladin" else SLOTS[slot],changes=vector))
                require(actual==check and min(actual["scores"])>0,"Converted item and full stat probe differ")
                row.update(direct=digest(actual),probe=digest(check),iterations=profile["iterations"])
        print(spec,len(group),"item and independent stat samples matched",flush=True)


def measure(database, native, bundle, reports):
    require((bundle/"WOWSIMS-REVISION").read_text().strip()==WOWSIMS and
            (native/"FOREVERSIMS-REVISION").read_text().strip()==FOREVERSIMS,"Engine revision mismatch")
    catalog=MarketCatalog.load(database)
    from loot_sources import locations
    from native_armor import placements
    from native_loot import passive_row
    ids=[]
    for ident in sorted({d["id"] for z in locations().values() for d in z["drops"]}):
        try:
            passive_row(catalog,ident,"spec",[ident])
        except ValueError as exc:
            if str(exc).startswith("StatBonusArmor "):
                ids.append(ident)
    index=COVERAGE["marketStatIndices"]
    bonus,armor=index["StatBonusArmor"],index["StatArmor"]
    rows=[]
    with Scorer(native) as scorer, subprocess.Popen([bundle/"stats"],stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,text=True) as proc:
        try:
            for spec,request in sorted(demos().items()):
                player=PlayerGear(request,catalog)
                engine,control=preset(native/"data",spec)
                control.update(iterations=2,duration=120,seed=3241701)
                base=scorer.score(engine,control)["stats"]["armor"]
                def native_change(slot,amount):
                    probe=dict(slot=slot if engine=="paladin" else SLOTS[slot],stat="armor",amount=amount)
                    return scorer.score(engine,control,probe)["stats"]["armor"]-base
                for ident in ids:
                    item=catalog.items[ident]
                    amount=item["scalingOptions"]["0"]["stats"][str(bonus)]
                    require(amount>0,"Expected positive bonus armor")
                    for slot in player.eligible_slots(item):
                        trial=import_request(deepcopy(request))
                        trial["raid"]["parties"][0]["players"][0]["equipment"]["items"][slot]={"id":ident}
                        updated=PlayerGear(trial,catalog)
                        if not updated.valid(updated.original):
                            continue
                        gear=list(SLOTS)[slot]
                        full=read_stats(proc,trial)
                        no_bonus=read_stats(proc,perturb(trial,bonus,-amount,slot))
                        no_armor=read_stats(proc,perturb(trial,armor,-amount,slot))
                        require(full[bonus]>no_bonus[bonus],f"{spec} {ident} {amount} {full[bonus]} {no_bonus[bonus]} {full[armor]} {no_bonus[armor]}")
                        rows.append(dict(spec=spec,id=ident,slot=gear,amount=amount,
                            fieldDelta=full[bonus]-no_bonus[bonus],bonusDelta=full[armor]-no_bonus[armor],baseDelta=full[armor]-no_armor[armor],
                            nativeDelta=native_change(gear,amount)))
        finally:
            proc.stdin.close()
    require(proc.returncode==0 and set(ids)=={row["id"] for row in rows},"Incomplete stat audit")
    compare_items(native,catalog,rows)
    measured={(r["spec"],r["id"],r["slot"],r["amount"]) for r in rows if "probe" in r}
    require(measured==placements(),"Scoped bonus armor placements differ from combat evidence")
    for row in rows:
        if "probe" in row:
            continue
        try:
            passive_row(catalog,row["id"],"spec",[row["id"]],spec=row["spec"],slot=row["slot"])
        except ValueError as exc:
            require(str(exc)=="Unverified bonus armor placement","Unexpected exclusion")
        else:
            raise ValueError("Unexpected bonus armor conversion")
    proof=dict(scope="Single swaps on measured native presets only.",catalog=CATALOG_SHA256,reference=WOWSIMS,native=FOREVERSIMS,rows=rows)
    (reports/"forever-armor-audit.json").write_text(json.dumps(proof,indent=2)+"\n")
    print(len(ids),"items",len(rows),"legal placements",flush=True)
    for spec in sorted(demos()):
        subset=[r for r in rows if r["spec"]==spec]
        print(spec,len(subset),sorted({tuple(round(r[k]/r["amount"],5)
            for k in ("bonusDelta","baseDelta","nativeDelta")) for r in subset}))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","native","bundle","reports"):
        parser.add_argument("--"+name,type=Path,required=True)
    measure(**vars(parser.parse_args()))
