"""Reconcile skill measurements, complete dungeon searches and localized DEV screenshots."""
import argparse
from collections import defaultdict
import hashlib
from itertools import product
from pathlib import Path

from gear_loksey_audit import NEW as OLD
from gear_regen_audit import pinned, read, require
from gear_utility_audit import coverage

NEW = "1baa0298ad91aa1d3be9b8e014c8be3cd978f1c4"
PREVIOUS = (
    ("forever-coverage","69ff329e6e5357a0f8127f2a1dd67121e1e1d462226291a08564653cf717908a"),
    ("remaining","7f60353ee82773e9b39708440f141e518c72acadbe8635c3160a4f127c00ec0f"),
)
ROGUE,HUNTER = "rogue-combat","hunter-marksmanship"
CASES = {
    280068: ("claws",ROGUE,15,"blackmaw-hold",["Elder Shaman Bloodmane"]),
    280026: ("grips",HUNTER,6,"shapers-terrace",["Snowtalon"]),
    280016: ("wrap",ROGUE,4,"shapers-terrace",["Venomridge"]),
    17754: ("trickster",HUNTER,8,"maraudon",["Лорд Злоязыкий"]),
    9414: ("oilskin",ROGUE,8,"uldaman",["Гримлок"]),
    18505: ("alternative",ROGUE,7,"dire-maul",["Стражник Фенгус","Стражник Слип'кик","Стражник Мол'дар"]),
    22207: ("sash",HUNTER,7,"blackrock-depths",["Император Дагран Тауриссан"]),
}


def controls(root):
    pinned(root/"table.json","6b63100804a53030d17fbe05bf100a704bc956a06607f2c28e8b447a50bcc2f1")
    pinned(root/"slots.json","5358268dc6829dd93f3993b81aefd710fd4bbc0f8274c158cad37342b8d03e22")
    files = sorted((root/"full").glob("*.json"))
    require(len(files)==37 and hashlib.sha256(b"".join(p.read_bytes() for p in files)).hexdigest()==
            "f75efbb44cff00aaa835f68415d4e32976af0076947927785d33a312b2e87670","Changed diagnostic run")
    domain = defaultdict(list)
    table = read(root,"table")
    pinned(root/"primary.json",table["primary"])
    primary = {(r["spec"],r["id"],r["slot"]):r for r in read(root,"primary")["rows"]}
    for entry,native in zip(table["rows"],read(root,"slots"),strict=True):
        spec,ident,slot,item,trial,row,direct = entry
        record = read(root,f"full/{spec}-{ident}-{slot}")
        source = primary[spec,ident,slot]
        require(record["direct"]==record["restored"]==direct and record["starts"]==750
                and record["trial"]==trial and record["row"]==row and record["item"]==source["item"]==item
                and record["primaryDelta"]==source["dpsPerUnit"] and source["full"]==source["original"]
                and native["changes"]=={slot:ident} and native["preset"]==spec and native["iterations"]==750
                and native["revision"]==table["native"] and native["duration"]==120 and native["seed"]==3241701
                and abs(native["dps"]-native["baseline"]-native["gain"])<1e-8,"Incorrect skill comparison")
        domain[ident].append(f"{spec} / {slot} / навыки и меткость")
    require(set(domain)==set(CASES) and len(primary)==37,"Incomplete placement set")
    return domain


def browser(root,web,job,ident):
    state,spec,_,_,names = CASES[ident]
    require(web["foreignGuestHTTP"]==404 and web["spec"]==spec and all(web.get(k)==v for k,v in job.items()
            if k not in ("domainSize","visited")),"Different guest or UI result")
    require(len(web["rows"])==4 and {(r["lang"],r["width"]) for r in web["rows"]}==
            set(product(("en","ru"),(390,1440))),"Missing browser size or language")
    for r in web["rows"]:
        shot = root/"ui"/f'forever-skills-{state}-{r["lang"]}-{r["width"]}.png'
        expected = names if r["lang"]=="ru" else [s["boss"] for s in job["bestDps"]["changes"][0]["sources"]]
        require(r["bosses"]==expected and not r["errors"] and not r["overflow"] and not r["clipped"]
                and r["primaryError"].startswith("± ") and shot.read_bytes().startswith(b"\x89PNG")
                and shot.stat().st_size>10000,"Incorrect browser evidence")
        if ident==18505:
            require("DPS · Δ" not in r["line"] and not r.get("profileLabel"),"Unverified belt displayed")
        else:
            require("DPS · Δ" in r["line"] and r["profileCaveat"] and r["profileLabel"],"Missing native result")


def audit(root,write=False):
    for phase in ("before","after","final"):
        snap = read(root,"smoke-"+phase)
        require(snap["origin"]=="https://dev.wowarcana.com" and snap["webImage"]=="wowarcana-dev-web:1649518e8"
                and snap["foreverWorker"]==(OLD if phase=="before" else NEW) and snap["guestSaved"]==0
                and snap["unverifiedRaidRequest"]==400 and all(snap[k]=="healthy" for k in
                ("web","api","forever-market","simulation","postgres","edge")),"Different DEV release")
    domain = controls(root)
    pinned(root/"reference.json","971ed8dff2af42052686dfa6ae7ddf256efd03ac91995731be9ac1599693142c")
    pinned(root/"preview.json","acc1af7b18ae46457fc473158f79b367c25dba5527c998bc639e1c47dec3ff06")
    reference,proof,ui = read(root,"reference"),read(root,"preview"),read(root,"ui/forever-skills-dev")
    pinned(root/"armor.json","6c90394069c785b59ffb8719becdd6464868b7d53b88e6b70ad6150c60880042")
    pinned(root/"occupied.json","6af5edf403ad650a44368f4588962835a37b880d2fac3bdfc7e718fc201d0903")
    occupied = read(root,"occupied")
    job = occupied["job"]
    swap, = job["bestDps"]["changes"]
    require(job["revision"]==NEW and job["slots"]==[15] and swap["oldItem"]=={"id":6220}
            and swap["item"]=={"id":280068} and job["bestDps"]["gain"]>0>job["native"]["gain"]
            and not job["native"]["emptySlots"] and occupied["after"]==reference["cases"]["280068"]["rows"][0]["samples"],
            "Wrong occupied slot or preset")
    belt, = [r for r in read(root,"armor")["rows"] if "fights" in r]
    require(belt["baseArmor"]==belt["withoutBonus"]==1697 and belt["converted"]==1767
            and belt["fights"]==[reference["cases"]["18505"]["rows"][0]["samples"]]*3,
            "Incorrect armor conversion")
    require(proof==read(root,"replay") and len(ui)==len(CASES),"Different native replays")
    for ident,web in zip(CASES,ui,strict=True):
        key = str(ident)
        _,spec,index,zone,_ = CASES[ident]
        old,now = read(root,"before/"+key),read(root,"after/"+key)
        case = reference["cases"][key]
        winner = max((x for x in case["rows"] if x["dpsPerUnit"]>1.96*x["standardError"]),key=lambda x:x["dps"])
        best = now["bestDps"]
        change, = best["changes"]
        require(old["revision"]==OLD and old["native"]=={"unsupported":True}
                and now==old | dict(revision=NEW,native=proof[key]) and now["slots"]==[index]
                and now["locations"]==[zone] and now["source"]=="loot" and now["mode"]=="full"
                and now["engineRevision"]==reference["reference"] and now["domainExhausted"]
                and now["visited"]==int(now["domainSize"])==now["scored"]+len(case["rejected"])
                and now["scored"]==1+len(case["rows"]) and now["simulationFights"]==750*now["scored"],
                "Unexpected changes or missing candidates")
        require(change["item"]=={"id":winner["id"]} and winner["id"]==case["winner"]==(18451 if ident==18505 else ident)
                and change["oldItem"]=={} and change["acquisition"]=="loot" and not best["lots"] and not best["purchases"]
                and now["budgetCopper"]==best["copper"]==0 and sorted(x["npcId"] for x in change["sources"])==winner["npcs"]
                and all(x["location"]==zone for x in change["sources"]) and abs(now["baselineDps"]-case["baseline"])<1e-8
                and abs(best["dps"]-winner["dps"])<1e-8 and abs(best["gain"]-winner["dpsPerUnit"])<1e-8
                and abs(best["gainStandardError"]-winner["standardError"])<1e-8,"Wrong source, winner or DPS")
        require(proof[key]=={"unsupported":True} if ident==18505 else proof[key]["preset"]==spec,
                "Unexpected preset")
        browser(root,web,now,ident)
    coverage(root,domain,write,items=762,placements=1944,previous=PREVIOUS)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("--write",action="store_true")
    args=parser.parse_args()
    audit(args.root,args.write)
    print("PASS")
