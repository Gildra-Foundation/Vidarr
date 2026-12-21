"""Reconcile main-hand comparisons, effect isolation, independent searches and DEV evidence."""
import argparse
import json
from collections import defaultdict
from itertools import product
from pathlib import Path

from gear_stationary_audit import NEW as OLD
from gear_regen_audit import pinned, read, require
from gear_utility_audit import coverage

NEW = "90ea91abc9b63c5cf35775e60b0664860fa19923"
PREVIOUS = (
    ("forever-coverage","eb19e8773db04d237429db1ac9ce4546895db77b301117b67bb7a2cc48621bd8"),
    ("remaining","f759201aa1df9a2b0f4e1c4d7581dbbd4a56541f08a462033fb07b97526f9696"),
)
HASHES = {
    "table.json":"ab226126e6d2f1cd5266e33ed805855015a81bb2d0a765a1e8cf0e1c71083f7f",
    "paired.json":"ed8ffcfaad59b3f77d53548e323acc5fa258b92deae547bfcf1cb3cb8f3c3000",
    "locked-events.json":"e2e584fd1a5efe75f4cfeeb8eff3d3c334285fb1b5aca2018b82a084a9fcd0e3",
    "preview.json":"3a981a6830ed8e2fc92b747009ca5cf2d62e5a65d287745295f7a6214e746c7a",
    "complete.json":"e41eb23eec913fd80f5709fb8c066069d582629c776e8489acb1bb7c4e9ae565",
    "placements.csv":"bdbf3d6934894d7e18f342b38e9b6980e0ed77b4b12978e70217a0c8a8029aba",
    "main0.jsonl":"7b6858d785905cd7b7ab1092523c1418f8713fa9677016fc5bdd611db8047cf0",
    "main1.jsonl":"c73b0cb7afef662f1d3dd9cae28b55f474816b89aedd2080c9d43f382be418ec",
    "native0.jsonl":"bd7a7a63de30b440036623ca2863f3a65774dcddc9ae5c9c8e3c7c0db3e9b893",
    "native1.jsonl":"3bcce1bf7eb6c678ba374f66257b4ddc305a8dc4af67865a1f5033fb69931bbe",
    "before/ripsaw.json":"456d19fe3d4328d018ed2cf27fe442c49ac9f1bad39fd71afd65d0d3ddcaace3",
    "before/lash.json":"fbf86726050ad34ef8afb180f07f04bd864e24f33fd786b29b62e0912b9fed90",
    "before/caster.json":"480a2b4d63bf212f8f9a4f11fc17433b75211138e3631d35546987bac990f26e",
    "before/paired.json":"ae7241dc37f8f504d0fdcd90070ebc428a5840be3a9e9898547d9ef6a52c55f8",
}


def controls(root):
    domain = defaultdict(list)
    table = read(root,"table")
    primary,native,skips = {},{},set()
    for part in ("0","1"):
        def rows(prefix):
            return [json.loads(line) for line in (root/(prefix+part+".jsonl")).read_text().splitlines()]
        header,*body = rows("main")
        require(header["revision"]==table["reference"] and header["catalog"]==table["catalog"],"Different engine")
        registry = header["registry"]
        for r in body:
            k = r["spec"],r["id"]
            require(k not in primary and r["samples"]==750 and r["slot"]==14 and r["hits"]>0
                    and (r["main"]>0)==r["positive"]==(r["full"]!=r["stripped"])
                    and (r["ranged"]>0)==(k[0]=="hunter-marksmanship"),"Bad primary control")
            primary[k] = r
        header,*body = rows("native")
        require(all(header[k]==table[k] for k in ("native","reference","catalog","patch","encounter")),"Wrong build")
        for r in body:
            k = r["spec"],r["id"]
            if "excluded" in r:
                skips.add(k)
                continue
            require(k not in native and r["starts"]==750 and (r["attempts"]>0)==r["positive"]
                    and r["after"]==r["observed"]==r["restored"],"Different native control")
            native[k] = r
    require(len(primary)==82 and len(native)==78 and skips=={("druid-balance",i) for i in (9475,11809,12583)}
            and {k for k,r in primary.items() if r["positive"]}=={("warrior-fury",9478),("rogue-combat",12590)}
            and {k for k,r in native.items() if r["positive"]}=={("rogue-combat",12590)},"Wrong control groups")
    require(len(table["rows"])==77 and {(s,i) for s,i,*_ in table["rows"]}==
            (native.keys()-{("rogue-combat",12590)})==(primary.keys()-skips-{("rogue-combat",12590),("warrior-fury",9478)}),
            "Inconsistent coverage")
    for spec,i,spell,rate,item,row,trial,after in table["rows"]:
        r = native[spec,i]
        info = registry[str(i)]
        require((item,row,trial,after)==(r["item"],r["row"],r["trial"],r["after"]) and
                info["sources"] and (info["item"],info["spell"],info["ppm"])==(item,spell,rate)
                and r["attempts"]==primary[spec,i]["main"]==0,"Different translation")
        domain[i].append(spec+" / main_hand / без ударов основной рукой")
    require(len(domain)==27,"Incomplete main hand coverage")
    return domain


def audit(root,write=False):
    for name,sha in HASHES.items():
        pinned(root/name,sha)
    for phase in ("before","after","final"):
        snap = read(root,"smoke-"+phase)
        require(snap["origin"]=="https://dev.wowarcana.com" and snap["webImage"]=="wowarcana-dev-web:c62960557"
                and snap["foreverWorker"]==(OLD if phase=="before" else NEW) and snap["guestSaved"]==0
                and snap["unverifiedRaidRequest"]==400 and all(snap[k]=="healthy" for k in
                ("web","api","forever-market","simulation","postgres","edge")),"Wrong DEV release")
    domain = controls(root)
    proof = read(root,"preview")
    require(len(proof)==4 and proof==read(root,"replay"),"Different replay")
    cases = read(root,"complete")["cases"] | {"paired":read(root,"paired")}
    locked = cases["paired"]
    events = read(root,"locked-events")
    require(locked["locked"]==locked["duplicate"]==18463 and locked["rejected"]==[9475,9477,18082]
            and len(events)==5 and all(r["main"]==0 and r["ranged"]>0 for r in events)
            and any(r["id"]==9478 and r["clone"]==r["samples"] for r in events),"Wrong locked pool")
    for key,case in cases.items():
        old,now = read(root,"before/"+key),read(root,"after/"+key)
        if key=="paired":
            require(old["native"]=={"unsupported":True} and case["winner"]==9478,"Changed original")
            old["native"] = proof[key]["native"]
        best = now["bestDps"]
        change, = best["changes"]
        top = max(case["rows"],key=lambda x:x["dps"])
        require(old["revision"]==OLD and now==old | dict(revision=NEW)
                and now["visited"]==int(now["domainSize"])==now["scored"]+(4 if key=="paired" else 0)
                and now["scored"]==len(case["rows"])+1 and now["slots"]==[14] and change["oldItem"]=={"id":6220}
                and now["domainExhausted"] and now["simulationFights"]==750*now["scored"]
                and proof[key]["winner"]==case["winner"]==top["id"] and change["item"]=={"id":top["id"]}
                and abs(top["dpsPerUnit"]-best["gain"])<1e-8 and abs(top["standardError"]-best["gainStandardError"])<1e-8,
                "Different search domain or ranking")
    web, = read(root,"ui/forever-mainhand-dev")
    job = read(root,"after/paired")
    require(web["foreignGuestHTTP"]==404 and job["native"]["noMeleeAttacks"] and job["native"]["gain"]<0
            and all(web.get(k)==v for k,v in job.items() if k not in ("domainSize","visited"))
            and len(web["rows"])==4 and {(r["lang"],r["width"]) for r in web["rows"]}==
            set(product(("en","ru"),(390,1440))),"Incomplete browser replay")
    for r in web["rows"]:
        warning = "В примере ForeverSims DPS ниже" if r["lang"]=="ru" else "DPS drops in the ForeverSims preset"
        require(not r["errors"] and not r["clipped"] and not r["overflow"] and r["summary"]==warning
                and "DPS · Δ" in r["line"] and r["profileCaveat"] and r["primaryError"].startswith("± "),"Bad comparison")
        for suffix in ("","-closed"):
            shot = root/"ui"/f'forever-mainhand-paired-{r["lang"]}-{r["width"]}{suffix}.png'
            require(shot.read_bytes().startswith(b"\x89PNG") and shot.stat().st_size>10000,"Bad UI evidence")
    coverage(root,domain,write,items=802,placements=2072,previous=PREVIOUS)
if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("--write",action="store_true")
    args=parser.parse_args()
    audit(args.root,args.write)
    print("PASS")
