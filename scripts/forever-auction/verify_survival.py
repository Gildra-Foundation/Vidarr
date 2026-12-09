"""Measure defensive loot and repeat health-sensitive slots with health probes."""
import argparse
import json
from pathlib import Path
import subprocess

from auctions import with_gear
from calibrate import digest, Scorer
from native_loot import catalog_data, NATIVE_SLOTS
from market_jobs import demos
from native_survival import HASHES,REVISIONS,PATCH,ENCOUNTER
from native_survival import EFFECTS, project, TUFT
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls
from verify_stationary import run
from verify_utility import primary


def observe(database,bundle,reference,health_reference,health_native,folder,spec,*,effects=EFFECTS,convert=project):
    for key in ("AXE","RELIC","JUSTICE","MANA","FOREVERSIMS"):
        name = key+"-REVISION"
        require((bundle/name).read_bytes()==(health_native/name).read_bytes(),"Different native patch")
    require((reference/"WOWSIMS-REVISION").read_bytes()==(health_reference/"WOWSIMS-REVISION").read_bytes(),
            "Different primary revision")
    catalog = MarketCatalog.load(database)
    engine,profile,original,player = dict(controls(bundle,catalog))[spec]
    profile.update(iterations=750,duration=120,seed=3241701)
    rows = []
    with Reference(reference/"score") as direct, subprocess.Popen(
            [health_reference/"score-health"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as proc:
        try:
            for ident in effects:
                if ident==TUFT:
                    continue
                for index in player.eligible_slots(catalog.items[ident]):
                    slot = NATIVE_SLOTS[index]
                    row = convert(catalog,ident,engine,spec,slot,original|{slot:ident})
                    trial = with_gear(engine,profile,original|{slot:row["id"]})
                    q = primary(player,index,ident)
                    q["simOptions"].update(iterations=750)
                    proc.stdin.write(json.dumps(q)+"\n")
                    proc.stdin.flush()
                    h = json.loads(proc.stdout.readline())
                    with (catalog_data(bundle,engine,{ident},[row]) as data,
                          Scorer(health_native,data) as diag, Scorer(bundle,data) as scorer):
                        out = diag.score(engine,trial)
                        out.pop("placement")
                        starts,losses = out.pop("starts"),out.pop("losses")
                        rows.append([ident,slot,h["starts"],h["losses"],starts,losses,
                                     h["scores"]==direct.score(q),out==scorer.score(engine,trial),
                                     digest(h["scores"]),digest(out)])
        finally:
            proc.stdin.close()
    require(proc.returncode==0,"Health worker failed")
    (folder/"health"/(spec+".json")).write_text(json.dumps(rows))



def export(folder):
    meta = dict(**REVISIONS,patch=PATCH,encounter=ENCOUNTER)
    rows,excluded = [],[]
    for spec in sorted(demos()):
        data = json.loads((folder/"profiles"/(spec+".json")).read_bytes())
        health = json.loads((folder/"health"/(spec+".json")).read_bytes())
        require(len(health)==4 and len(data["rows"])==6 and not data["skipped"] and
                all(data[k]==v for k,v in meta.items()),"Unexpected inputs")
        for r in data["rows"]:
            i,slot = r["id"],r["slot"]
            require(r["spec"]==spec and r["item"]==HASHES[i] and r["effects"]==EFFECTS[i] and r["sources"]
                    and r["primary"]==r["stripped"] and r["samples"]==r["nativeSamples"]==750
                    and r["after"]==r["injected"]==r["diagnostic"],"Mismatch in item or scores")
            if i!=TUFT:
                trial, = [h for h in health if h[:2]==[i,slot]]
                require(trial[2]==trial[4]==750 and trial[6:]==[True,True,r["primary"],r["after"]],
                        "Health probes changed the outcomes")
                if trial[3] or trial[5]:
                    excluded.append([spec,i,slot,trial[3],trial[5]])
                    continue
            rows.append([r[k] for k in ("spec","id","slot","item","row","trial","after")])
    require(len({tuple(r[:3]) for r in rows+excluded})==54,"Missing defensive tests")
    (folder/"table.json").write_text(json.dumps(dict(**meta,rows=sorted(rows)),indent=2)+"\n")
    (folder/"excluded.json").write_text(json.dumps(excluded,indent=2)+"\n")
    print(len(rows),len(excluded))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","probe","reference","health-reference","health-native","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    args = parser.parse_args()
    for part in ("profiles","health"):
        (args.folder/part).mkdir(parents=True,exist_ok=True)
    for spec in sorted(demos()):
        run(args.database,args.bundle,args.reference,args.probe,args.folder/"profiles"/(spec+".json"),
            [spec],effects=EFFECTS,convert=project)
        observe(args.database,args.bundle,args.reference,args.health_reference,args.health_native,args.folder,spec)
    export(args.folder)
