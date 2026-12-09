"""Reconcile health and armor trials, staff sources, independent searches and DEV evidence."""
import argparse
from collections import defaultdict
from itertools import product
from pathlib import Path

from gear_ironweave_audit import NEW as OLD
from gear_regen_audit import pinned, read, require
from gear_utility_audit import coverage

NEW = "3eefaebe94b585674ae083ced4f8a3f109fd388c"
PREVIOUS = (
    ("forever-coverage","45f190c67d49f0d2c2b343ef8585fa645821d88cfdc1870421cbc7f3890915c4"),
    ("remaining","52ea6c18c68166d2e6553b21e0b62911a959b6141aefc29a789dc9ff31eedd56"),
)
HASHES = {
    "primary":"1ad7d10c08b4fd531a250eb15222d619a193d2ef738cff312e6e8afce15b8d4b",
    "table":"efafbed0d0a4daea2e17e5130e3d79ae676f55ff85cfc4578df34eed594b7e3b",
    "preview":"5837fb689f96b8b9c6e1beec0bf4ed9de31a3561c7d093052c144877e4621b0b",
    "complete":"ace162cedec22167d65301235c407e6a22d4984156ca5568a72803370c19e229",
    "before/druid":"af6f2bad98632f8444727de2c28409d9e484d2878d7bb0aea666ce117b9f6db9",
    "before/hunter":"a11a16e20a923939b22c47acea34554ba0c5990682a6b017fd0bc7de444dddec",
    "before/priest":"c0436d512961796e15a8ff780efcc89e4064261c698e06c52264a0d7487e697f",
    "before/shaman":"4420718e5e1ac8964f94cc023cabd85ccf43d7f2e7dd767fd46dd0d67db8c07f",
}


def controls(root):
    domain = defaultdict(list)
    table = read(root,"table")
    primary = read(root,"primary")
    proof = read(root,"preview")
    require(table["primary"]==HASHES["primary"] and len(primary["excluded"])==5,"Different primary controls")
    for record,source in zip(table["rows"],primary["rows"],strict=True):
        spec,ident,slot = (record[k] for k in ("spec","id","slot"))
        native = proof[spec.split("-")[0]]["native"]
        require(all(record[k]==source[k] for k in ("spec","id","slot","item"))
                and source["bonusDelta"] in (0,source["armorDelta"]) and source["losses"]>0
                and source["starts"]==record["starts"]==750 and record["losses"]==0
                and record["direct"]==record["restored"] and record["scores"]==record["strippedScores"]
                and abs(record["armor"]-record["stripped"]-source["bonusDelta"])<1e-8
                and native["changes"]=={slot:ident} and not native["emptySlots"] and native["preset"]==spec
                and native["iterations"]==750 and native["revision"]==table["native"]
                and native["unmodeledHealthPer5"]==18 and abs(native["dps"]-native["baseline"]-native["gain"])<1e-8,
                "Unexpected staff conversion")
        domain[ident].append(f"{spec} / {slot} / Stoneflower")
    require(set(domain)=={18353} and len(set(domain[18353]))==4,"Bad coverage")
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
    require(len(proof)==4 and proof==read(root,"replay"),"Different replay")
    for key,case in read(root,"complete")["cases"].items():
        old,now = read(root,"before/"+key),read(root,"after/"+key)
        if key!="hunter":
            require(old["native"]=={"unsupported":True} and case["winner"]==18353,"Unexpected staff winner")
            old["native"] = proof[key]["native"]
        require(any(r["id"]==18353 and r["npcs"]==[11489] for r in case["rows"]),"Wrong source")
        best = now["bestDps"]
        change, = best["changes"]
        top = max(case["rows"],key=lambda x:x["dps"])
        require(old["revision"]==OLD and now==old | dict(revision=NEW)
                and now["visited"]==int(now["domainSize"])==now["scored"]==len(case["rows"])+1
                and now["domainExhausted"] and now["simulationFights"]==750*now["scored"]
                and proof[key]["winner"]==case["winner"]==top["id"] and change["item"]=={"id":top["id"]}
                and abs(top["dpsPerUnit"]-best["gain"])<1e-8 and abs(top["standardError"]-best["gainStandardError"])<1e-8,
                "Different search domain or ranking")
    for key,web in zip(("druid","priest"),read(root,"ui/forever-stoneflower-dev"),strict=True):
        now = read(root,"after/"+key)
        require(web["foreignGuestHTTP"]==404 and web["spec"]==now["native"]["preset"] and now["native"]["gain"]<0
                and all(web.get(k)==v for k,v in now.items() if k not in ("domainSize","visited"))
                and len(web["rows"])==4 and {(r["lang"],r["width"]) for r in web["rows"]}==
                set(product(("en","ru"),(390,1440))),"Incomplete browser replay")
        for r in web["rows"]:
            shot = root/"ui"/f'forever-stoneflower-{key}-{r["lang"]}-{r["width"]}.png'
            require(not r["errors"] and not r["clipped"] and not r["overflow"]
                    and shot.read_bytes().startswith(b"\x89PNG") and shot.stat().st_size>10000,"Bad UI evidence")
            note = "Расчёт DPS не учитывает восстановление здоровья." if r["lang"]=="ru" else "DPS excludes health regeneration."
            require(note in r["utilityNote"] and "DPS · Δ" in r["line"] and r["profileCaveat"],"Missing health warning")
    coverage(root,domain,write,items=769,placements=1962,previous=PREVIOUS)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("--write",action="store_true")
    args=parser.parse_args()
    audit(args.root,args.write)
    print("PASS")
