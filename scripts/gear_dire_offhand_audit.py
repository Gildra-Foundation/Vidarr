"""Reconcile off-hand controls, conditional bonuses, independent searches and DEV evidence."""
import argparse
from collections import defaultdict
from itertools import product
from pathlib import Path

from gear_stoneflower_audit import NEW as OLD
from gear_regen_audit import pinned, read, require
from gear_utility_audit import coverage

NEW = "240e60ce26c5a9ff8cf8cfc692a8bc2d658e26c9"
PREVIOUS = (
    ("forever-coverage","fe75d02824472dba093f8ec18fdbbe6a2d937fc8f16b60d74909039915a18a10"),
    ("remaining","e77ff96732be2ed967d57b6d8f86b269564a1d907ca45a8a3403ed52b9810124"),
)
HASHES = {
    "primary":"c66bf73ba2474938e1e0034dda923fb4d7867663ebad022313ac630df878a19d",
    "table":"2259a71f1f3c9968fdbba3df4b97bd94f65f0f2a6f4478ef97d1d6c4dd10c025",
    "preview":"dda1c0c14321da20a7f1c8f0d8c274276ddb5dacff7248f4a5175d1b8d447073",
    "complete":"ecad01dbf8cd7563ab82836faf75b8668f26658d1abf3c92701cc84324c40997",
    "before/hunter":"4c969fa98f30ecfa46dbd080bd92310147370efbc1b6ef855c155ea6245c8af8",
    "before/elemental":"0c226cacc5607e5d523ce0301ef4d5389ce8b7e8fb2b1087ec8285687f0ca209",
}


def controls(root):
    domain = defaultdict(list)
    table,primary,proof = (read(root,k) for k in ("table","primary","preview"))
    require(table["primary"]==HASHES["primary"] and primary["sources"]==[["dire-maul",11486]]
            and primary["iterations"]==750 and len(primary["checks"])==4
            and set(primary["checks"].values())=={primary["full"]},"Changed dagger effects")
    for record in table["rows"]:
        ident,target = record["id"],record["target"]
        native = proof["hunter" if target==3 else "elemental"]["native"] if target else proof[str(ident)]
        require(record["spec"]==native["preset"]=="hunter-marksmanship" and record["attempts"]==0
                and record["starts"]==native["iterations"]==750 and record["after"]==record["restored"]
                and native["changes"]=={"off_hand":ident} and native["emptySlots"]==["off_hand"]
                and native["revision"]==table["native"] and abs(native["dps"]-native["baseline"]-native["gain"])<1e-8,
                "Unexpected off-hand control")
        if target:
            require(ident==18310 and native["targetType"]==target and native["bonusActive"]==(target==4)
                    and record["stats"]==dict(agility=5,attackPower=36 if target==4 else 18),"Wrong target bonus")
        elif ident==18392:
            require(record["item"]==primary["item"] and record["stats"]=={"agility":3},"Changed dagger")
        else:
            require(ident==18463 and native["unmodeledUtilitySpell"]==1302345,"Missing utility caveat")
        label = {3:"Дракон",4:"Элементаль",None:"Human"}[target]
        domain[ident].append("hunter-marksmanship / off_hand / "+label)
    require(set(domain)=={18310,18392,18463} and len(set(domain[18310]))==2,"Bad coverage")
    return domain


def audit(root,write=False):
    for key,sha in HASHES.items():
        pinned(root/(key+".json"),sha)
    for phase in ("before","after","final"):
        snap = read(root,"smoke-"+phase)
        require(snap["origin"]=="https://dev.wowarcana.com" and snap["webImage"]=="wowarcana-dev-web:1649518e8"
                and snap["foreverWorker"]==(OLD if phase=="before" else NEW) and snap["guestSaved"]==0
                and snap["unverifiedRaidRequest"]==400 and all(snap[k]=="healthy" for k in
                ("web","api","forever-market","simulation","postgres","edge")),"Wrong DEV release")
    domain = controls(root)
    proof = read(root,"preview")
    require(len(proof)==6 and proof==read(root,"replay"),"Different replay")
    for key,case in read(root,"complete")["cases"].items():
        old,now = read(root,"before/"+key),read(root,"after/"+key)
        require(old["native"]=={"unsupported":True} and case["winner"]==18310,"Unexpected winner")
        old["native"] = proof[key]["native"]
        pool = {r["id"]:r for r in case["rows"]}
        require(set(pool)=={18392,18310,18463,18462,18347} and pool[18310]["npcs"]==[11492]
                and pool[18392]["samples"]==read(root,"primary")["full"],"Wrong source or profile")
        best = now["bestDps"]
        change, = best["changes"]
        top = max(case["rows"],key=lambda x:x["dps"])
        require(old["revision"]==OLD and now==old | dict(revision=NEW)
                and now["visited"]==int(now["domainSize"])==7 and now["scored"]==len(case["rows"])+1==6
                and now["domainExhausted"] and now["simulationFights"]==750*now["scored"]
                and proof[key]["winner"]==case["winner"]==top["id"] and change["item"]=={"id":top["id"]}
                and abs(top["dpsPerUnit"]-best["gain"])<1e-8 and abs(top["standardError"]-best["gainStandardError"])<1e-8,
                "Different search domain or ranking")
    for key,web in zip(("hunter","elemental"),read(root,"ui/forever-dire-offhand-dev"),strict=True):
        now = read(root,"after/"+key)
        require(web["foreignGuestHTTP"]==404 and web["spec"]==now["native"]["preset"] and now["native"]["gain"]>0
                and all(web.get(k)==v for k,v in now.items() if k not in ("domainSize","visited"))
                and len(web["rows"])==4 and {(r["lang"],r["width"]) for r in web["rows"]}==
                set(product(("en","ru"),(390,1440))),"Incomplete browser replay")
        for r in web["rows"]:
            shot = root/"ui"/f'forever-dire-offhand-{key}-{r["lang"]}-{r["width"]}.png'
            require(not r["errors"] and not r["clipped"] and not r["overflow"]
                    and shot.read_bytes().startswith(b"\x89PNG") and shot.stat().st_size>10000,"Bad UI evidence")
            labels = {"ru":("Дракон · Бонус предмета не действует против этой цели",
                            "Элементаль · Бонус предмета действует против этой цели"),
                      "en":("Dragonkin · Item bonus inactive against this target",
                            "Elemental · Item bonus active against this target")}
            require(r["bonus"]==labels[r["lang"]][key=="elemental"] and "DPS · Δ" in r["line"]
                    and r["profileCaveat"],"Missing target warning")
    coverage(root,domain,write,items=770,placements=1966,previous=PREVIOUS)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("--write",action="store_true")
    args=parser.parse_args()
    audit(args.root,args.write)
    print("PASS")
