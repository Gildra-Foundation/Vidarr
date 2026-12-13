"""Measure non-attacking slot 17 on the pinned presets and an active Hunter control."""
import argparse
from copy import deepcopy
import json
import math
from pathlib import Path
import subprocess

from auctions import with_gear, EquipLimits
from calibrate import digest, Scorer, SLOTS
from inventory import FOREVERSIMS, WOWSIMS
from market_jobs import import_request
from native_armor import BONUS
from native_loot import catalog_data
from native_ranged import stat_row
from player_gear import PlayerGear
from reference_calibrate import Reference
from variants import CATALOG_SHA256, MarketCatalog, Variant
from verify_dev_gear import require
from verify_hand_armor import primary
from verify_native_drops import controls, neutral_data
from verify_native_hands import candidates, check_state


def without_damage(record):
    return {k:v for k,v in record.items()
            if k not in ("weaponDamageMin","weaponDamageMax","weaponSpeed","spellSchool")}


def hunter(bundle, diagnostic, profile, gear):
    ident = gear["ranged"]
    items = json.loads((bundle/"data/items.json").read_bytes())["items"]
    row, = [r for r in items if r["id"]==ident]
    trial = with_gear("spec", profile, gear)
    # Keep a nonzero damage value to avoid the engine's missing-slot fallback.
    weak = row | dict(weaponDamageMin=1,weaponDamageMax=1)
    with (catalog_data(bundle,"spec",{ident},[weak]) as modified,
          Scorer(bundle) as direct, Scorer(diagnostic) as counter,
          Scorer(bundle,modified) as alternate):
        actual = direct.score("spec",trial)
        observed = counter.score("spec",trial)
        changed = alternate.score("spec",trial)
    starts, attempts = observed.pop("starts"), observed.pop("attempts")
    state = observed.pop("placement")
    require(starts==750 and attempts>=750 and actual==observed and state["ranged"]["id"]==ident
            and actual["scores"]!=changed["scores"],"Inactive Hunter control")
    return dict(id=ident,starts=starts,attempts=attempts,direct=digest(actual),reduced=digest(changed))


def verify(database,bundle,diagnostic,reference,stats,report,specs):
    for folder in (bundle,diagnostic):
        require((folder/"FOREVERSIMS-REVISION").read_text().strip()==FOREVERSIMS,"Wrong native revision")
    for folder in (reference,stats):
        require((folder/"WOWSIMS-REVISION").read_text().strip()==WOWSIMS,"Wrong reference revision")
    catalog = MarketCatalog.load(database)
    domain, refused = {}, {}
    for i, sources in candidates(catalog).items():
        if catalog.items[i].get("rangedWeaponType") not in (4,5):
            continue
        require(any(s[2] for s in sources),"Inaccessible source")
        try:
            domain[i] = stat_row(catalog,i)
        except ValueError as exc:
            refused[i] = str(exc)
    require(len(domain)==15 and set(refused)=={5198,274292,274425,13534},"Review ranged drops")
    rows, positive = [], None
    with (Reference(reference/"score") as fight,
          subprocess.Popen([stats/"stats"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as proc):
        try:
            for spec,(engine,profile,original,player) in controls(bundle,catalog):
                if spec.endswith("-orc-control") or (specs and spec not in specs):
                    continue
                profile.update(iterations=750,duration=120,seed=3241701)
                if spec=="hunter-marksmanship":
                    positive = hunter(bundle,diagnostic,profile,original)
                    print("hunter",positive["attempts"],flush=True)
                records = {i:r for i,r in domain.items() if 16 in player.eligible_slots(catalog.items[i])}
                if not records:
                    continue
                require(engine=="spec" and not original.get("ranged"),"Unexpected starting slot")
                print(spec,len(records),flush=True)
                with (catalog_data(bundle,engine,set(records),list(records.values())) as data,
                      catalog_data(bundle,engine,set(records),[without_damage(r) for r in records.values()]) as altered,
                      neutral_data(data,set(records)) as blank,
                      Scorer(bundle,data) as direct, Scorer(diagnostic,data) as counter,
                      Scorer(bundle,blank) as probe, Scorer(bundle,altered) as stripped):
                    for ident, record in sorted(records.items()):
                        item = catalog.items[ident]
                        gear = original | {"ranged":ident}
                        require(EquipLimits(catalog.items).valid(gear),"Illegal placement")
                        trial = with_gear(engine,profile,gear)
                        actual = direct.score(engine,trial)
                        observation = counter.score(engine,trial)
                        starts, attempts = observation.pop("starts"), observation.pop("attempts")
                        require(starts==750 and attempts==0 and
                                observation["placement"]["ranged"].get("spellSchool")==item.get("spellSchool"),
                                "Active ranged rotation or different school")
                        check_state(engine,gear,"ranged",record,item,actual,observation)
                        replay = probe.score(engine,trial,dict(slot=SLOTS["ranged"],changes=record["stats"]))
                        passive = stripped.score(engine,trial)
                        require(actual==replay==passive and min(actual["scores"])>0,"Different ranged contribution")
                        amount = catalog.raw_stats(Variant(ident)).get(BONUS)
                        if amount:
                            control = primary(proc,fight,spec,catalog,ident,"ranged",amount)
                            removed = direct.score(engine,trial,dict(slot=SLOTS["ranged"],stat="armor",amount=-amount))
                            delta = actual["stats"]["armor"]-removed["stats"]["armor"]
                            control["nativeDelta"] = delta
                            if not (delta>0 and math.isclose(control["bonus"],delta,abs_tol=1e-8,rel_tol=0)
                                    and math.isclose(control["ordinary"],delta,abs_tol=1e-8,rel_tol=0)
                                    and control["minusBonusScores"]==control["minusOrdinaryScores"]):
                                print("REJECT",spec,ident,control,flush=True)
                                continue
                        else:
                            q = import_request(deepcopy(player.request))
                            q["raid"]["parties"][0]["players"][0]["equipment"]["items"][16] = {"id":ident}
                            p = PlayerGear(q,catalog)
                            require(p.valid(p.original),"Illegal primary placement")
                            q["simOptions"] = dict(iterations=32,randomSeed="3241701",useLabeledRands=True)
                            values = fight.score(q)
                            require(len(values)==32 and min(values)>0,"Invalid primary sample")
                            control = dict(fullScores=digest(values))
                        rows.append(dict(spec=spec,id=ident,race=profile["race"],item=digest(item),row=digest(record),
                                         trial=digest(trial),starts=starts,attempts=attempts,reference=control,
                                         direct=digest(actual),probe=digest(replay),passive=digest(passive)))
                        print(spec,ident,"PASS",flush=True)
        finally:
            proc.stdin.close()
    require(proc.returncode==0,"Stats worker failed")
    report.write_text(json.dumps(dict(catalog=CATALOG_SHA256,native=FOREVERSIMS,reference=WOWSIMS,
                                      rows=rows,hunter=positive,refused=refused),indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database","bundle","diagnostic","reference","stats","report"):
        parser.add_argument("--"+key,type=Path,required=True)
    parser.add_argument("--specs",nargs="*")
    verify(**vars(parser.parse_args()))
