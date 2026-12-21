"""Audit expertise measurements, DEV search scope and the unchanged top-ranked items."""
import argparse
from itertools import product
from pathlib import Path

from gear_regen_audit import pinned, read, require
from gear_skill_audit import NEW as OLD
from gear_utility_audit import coverage

NEW = "2c1991eef61277d224f5e2617700118cb1a964a9"
PREVIOUS = (
    ("forever-coverage","849b8f43584ea958dc6b215d22a764637ec61161baaf1af4c6a3412acc29f2d1"),
    ("remaining","bd77088f9220976b067243d0b2bb1bb2e51b90c01c46582047ad6a642cfc1155"),
)
CASES = (
    ("before","hold","blackmaw-hold",280059,280056,"Impaan the Imprisoner"),
    ("spire","spire","blackrock-spire",13163,22335,"Лорд Вальтхалак"),
)
HUNTER = "hunter-marksmanship"
HASHES = {
    "preview":"59cf7f12ed0d09614b9189884ba3f7227397228524fdc1feefbc404144f33bcd",
    "results":"5017e903e03449597a0fa103658bfa765815bdd51b3b6d9da72049c97473a354",
    "table":"1cb8510a85149c19ab65e217d2e250846453507968344bbee3806add40984e17",
    "rank":"03b0cca04f14a7743a8a22bd019f1acd04221b43b132e21831d0f16c75f72501",
    "before":"833b99f6ffb346d54608a730819e283ed1c432f4330e9e18f2adbe8c2531c788",
    "spire":"2643c565d84f8f63a51dfebcf0d2b5685c5762210c0ea9d0b9afdd67bb4851e5",
    "seeds/13163":"d91c5ade989a9bac249d91e0be52eee150c6fc6e207f57adbdbd04190cb67367",
    "seeds/18392":"4c0807e8285c1af25ed946221c31820c2e0dadd3cadb1dccea92e0b6495eb560",
    "seeds/280059":"9d6411269b4e09423b1ffdf31a144866c7d9a3146483888873227449a02c9028",
}


def audit(root,write=False):
    for key,sha in HASHES.items():
        pinned(root/(key+".json"),sha)
    for phase in ("before","after","final"):
        snap = read(root,"smoke-"+phase)
        require(snap["origin"]=="https://dev.wowarcana.com" and snap["webImage"]=="wowarcana-dev-web:1649518e8"
                and snap["foreverWorker"]==(OLD if phase=="before" else NEW) and snap["guestSaved"]==0
                and snap["unverifiedRaidRequest"]==400 and all(snap[k]=="healthy" for k in
                ("web","api","forever-market","simulation","postgres","edge")),"Wrong DEV release")
    source = read(root,"results")
    rows = {(r["spec"],r["id"]):r for r in source["rows"]}
    require(len(rows)==9 and all(r["full"]==r["restored"] for r in rows.values()),"Bad restoration")
    for ident in (13163,18392,280059):
        trial = read(root,"seeds/"+str(ident))
        control = rows["warrior-fury",ident]
        require(trial["samples"]==6000 and len({r["seed"] for r in trial["rows"]})==8
                and all(trial["rows"][0][k]==control[k] for k in ("full","removed"))
                and control["clearOffHand"]==(ident!=18392),"Different warrior baseline")
    reference = read(root,"rank")
    proof = read(root,"preview")
    require(proof==read(root,"replay"),"Different direct replay")
    table = read(root,"table")
    require(table["primary"]==HASHES["results"] and len(table["rows"])==2,"Unexpected native scope")
    browser = read(root,"ui/forever-expertise-dev")
    domain = {}
    for case,web in zip(CASES,browser,strict=True):
        name,state,zone,ident,winner,boss = case
        record, = [r for r in table["rows"] if r["id"]==ident]
        native = proof[zone]
        require(record["spec"]==HUNTER and record["attempts"]==0 and record["starts"]==750
                and record["after"]==record["restored"] and rows[HUNTER,ident]["identicalFights"]==750
                and native["changes"]=={"main_hand":ident} and native["preset"]==HUNTER
                and native["iterations"]==750 and native["revision"]==table["native"]
                and abs(native["gain"]-record["gain"])<1e-8,"Wrong native projection")
        domain[ident] = [HUNTER+" / main_hand / мастерство"]
        old,now = read(root,name),read(root,name+"-after")
        pool = reference["zones"][zone]
        top = max(pool["rows"],key=lambda x:x["dps"])
        best = now["bestDps"]
        change, = best["changes"]
        require(old["revision"]==OLD and now==old | dict(revision=NEW) and now["slots"]==[14]
                and now["locations"]==[zone] and now["domainExhausted"]
                and now["visited"]==int(now["domainSize"])==now["scored"]==len(pool["rows"])+1
                and now["simulationFights"]==750*now["scored"] and winner==pool["winner"]==top["id"]
                and change["item"]=={"id":winner} and change["oldItem"]=={"id":6220}
                and abs(top["dpsPerUnit"]-best["gain"])<1e-8 and abs(top["standardError"]-best["gainStandardError"])<1e-8,
                "Unexpected ranking or search domain")
        require(web["foreignGuestHTTP"]==404 and web["spec"]==HUNTER
                and all(web.get(k)==v for k,v in now.items() if k not in ("domainSize","visited"))
                and len(web["rows"])==4 and {(r["lang"],r["width"]) for r in web["rows"]}==
                set(product(("en","ru"),(390,1440))),"Incomplete browser replay")
        for r in web["rows"]:
            shot = root/"ui"/f'forever-expertise-{state}-{r["lang"]}-{r["width"]}.png'
            require(r["bosses"]==[boss if r["lang"]=="ru" else change["sources"][0]["boss"]]
                    and not r["errors"] and not r["clipped"] and not r["overflow"]
                    and "DPS · Δ" in r["line"] and r["profileCaveat"] and r["profileLabel"]
                    and shot.read_bytes().startswith(b"\x89PNG") and shot.stat().st_size>10000,"Bad UI evidence")
    coverage(root,domain,write,items=764,placements=1946,previous=PREVIOUS)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("--write",action="store_true")
    args=parser.parse_args()
    audit(args.root,args.write)
    print("PASS")
