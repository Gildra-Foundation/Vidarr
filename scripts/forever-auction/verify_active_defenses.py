"""Measure active defenses against actual vacant slots and loss counters."""
import argparse
import json
from pathlib import Path

from calibrate import digest
from native_loot import NATIVE_SLOTS
from native_survival import ACTIVE, HASHES, convert
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls
from verify_stationary import run
from verify_survival import observe
from verify_utility import primary

SPECS = ("rogue-combat","warrior-fury")
STATLESS = (13143,13164)


def baseline(database,bundle,reference,folder):
    catalog = MarketCatalog.load(database)
    profiles = dict(controls(bundle,catalog))
    with Reference(reference/"score") as direct:
        for spec in SPECS:
            player = profiles[spec][3]
            rows = []
            for i in STATLESS:
                for index in player.eligible_slots(catalog.items[i]):
                    q = primary(player,index,i)
                    q["simOptions"].update(iterations=750)
                    equipped = direct.score(q)
                    q["raid"]["parties"][0]["players"][0]["equipment"]["items"][index] = {}
                    bare = direct.score(q)
                    require(len(bare)==750 and equipped==bare,"Different empty slot")
                    rows.append([i,NATIVE_SLOTS[index],digest(equipped),digest(bare)])
            (folder/(spec+"-base.json")).write_text(json.dumps(rows))


def export(folder):
    rows = []
    meta = None
    for spec in SPECS:
        profile = json.loads((folder/"profiles"/(spec+".json")).read_bytes())
        control = json.loads((folder/(spec+"-base.json")).read_bytes())
        health = json.loads((folder/"health"/(spec+".json")).read_bytes())
        info = {k:v for k,v in profile.items() if k not in ("rows","skipped")}
        require(not profile["skipped"] and (meta is None or meta==info) and len(profile["rows"])==6
                and len(control)==4 and len(health)==6,"Unexpected defensive domain")
        meta = info
        for r in profile["rows"]:
            i,slot = r["id"],r["slot"]
            h, = [v for v in health if v[:2]==[i,slot]]
            require(r["item"]==HASHES[i] and r["effects"]==ACTIVE[i] and r["spec"]==spec and r["sources"]
                    and h[2]==h[4]==r["samples"]==r["nativeSamples"]==750
                    and h[6:]==[True,True,r["primary"],r["after"]] and r["primary"]==r["stripped"]
                    and r["after"]==r["diagnostic"]==r["injected"],"Different active control")
            if i in STATLESS:
                require([i,slot,r["primary"],r["primary"]] in control,"Different primary baseline")
            if not h[3] and not h[5]:
                require(spec=="rogue-combat","Unreviewed health change")
                rows.append([r[k] for k in ("spec","id","slot","item","row","trial","after")])
    require(len({tuple(r[:3]) for r in rows})==len(rows)==6,"Missing active controls")
    (folder/"table.json").write_text(json.dumps(dict(**meta,rows=sorted(rows)),indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","probe","reference","health-reference","health-native","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    args = parser.parse_args()
    for part in ("profiles","health"):
        (args.folder/part).mkdir(parents=True,exist_ok=True)
    for spec in SPECS:
        run(args.database,args.bundle,args.reference,args.probe,args.folder/"profiles"/(spec+".json"),
            [spec],effects=ACTIVE,convert=convert,statless=STATLESS)
        observe(args.database,args.bundle,args.reference,args.health_reference,args.health_native,args.folder,
                spec,effects=ACTIVE,convert=convert)
    baseline(args.database,args.bundle,args.reference,args.folder)
    export(args.folder)
