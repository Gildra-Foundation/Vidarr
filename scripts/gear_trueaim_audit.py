"""Reconcile glove comparisons, effect isolation, independent searches and DEV evidence."""
import argparse
from collections import defaultdict
from itertools import product
from pathlib import Path

from gear_dire_offhand_audit import NEW as OLD
from gear_regen_audit import pinned, read, require
from gear_utility_audit import coverage

NEW = "0ec7fc705c921525e20425efa4efbcdb50553e6f"
PREVIOUS = (
    ("forever-coverage","613be812259c0279773e86388a0bd573203132c5a0c2e71315e47ea841969ef4"),
    ("remaining","f921d8f93aa512d9e1e866feb5734bc01d0d2f6a08ab9a07b5c97765d2ee867d"),
)
HASHES = {
    "primary":"1a43261dc48f62f7b694ef4f7049c217e90c2cb838a800289d33201268675e02",
    "table":"49b56d6e51f21e6c7ac08797bf940908fe0546be362c49cbe74adeb95df772e6",
    "preview":"6345cb3d126f33c3feab7c5550df1daadcd0335da7172d1510717928b83f9a4b",
    "complete":"e5a3176cf3aa5dcd91157fcf490ed07a55c97dfb054c069ea4d4b6246541af2f",
    "before/hunter":"4f220816e958f63ea2d3834f200ce88b25c7cdcc5027a3535b03ea8a99264441",
    "before/shaman":"dd0804528c42e7d6cdaf72ca38b04dfbd0719ba62f8de46d2ad52e1097360e03",
    "before/paladin":"20d51cfcb646bf0bff2dcb419f15da3bcc880f18b5ee6649f18003576797d9e0",
    "before/warrior":"d8329ef37bb549087bf2e3c6ff4fec66b319a6c3b934ba161728fcf4fbe450ef",
}


def controls(root):
    domain = defaultdict(list)
    table,primary,proof = (read(root,k) for k in ("table","primary","preview"))
    require(table["primary"]==HASHES["primary"] and primary["sources"]==[["blackrock-spire",9236]]
            and primary["iterations"]==750 and len(primary["excluded"])==5,"Wrong gloves or source")
    for spec,result in primary["rows"].items():
        key = spec.split("-")[0]
        effects = result["removed"]
        require((effects["physical"]["scores"]==result["full"])==(key=="shaman")
                and (effects["rangedHit"]["scores"]!=result["full"])==(key=="hunter")
                and (effects["both"]["scores"]==result["full"])==(key=="shaman")
                and (proof[key]["native"] is None)==(key in ("warrior","paladin")),"Changed effect domain")
    for r in table["rows"]:
        spec = r["spec"]
        key = spec.split("-")[0]
        native = proof[key]["native"]
        require(r["item"]==primary["item"] and r["iterations"]==native["iterations"]==750
                and r["after"]==r["restored"] and r["samples"]==r["cross"] and r["melee"]==0
                and (r["ranged"]>0)==(key=="hunter") and r["stats"]["rangedHit"]==3
                and r["stats"].get("rangedDamage",0)==int(key=="hunter")
                and native["changes"]=={"hands":13255} and native["emptySlots"]==["hands"]
                and native["preset"]==spec and native["revision"]==table["native"]
                and abs(native["baseline"]-r["baseline"])<1e-8 and abs(native["dps"]-r["dps"])<1e-8
                and abs(native["dps"]-native["baseline"]-native["gain"])<1e-8,"Unexpected glove conversion")
        domain[13255].append(spec+" / hands / Trueaim")
    require(len(set(domain[13255]))==2,"Bad coverage")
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
        if key=="hunter":
            require(old["native"]=={"unsupported":True} and case["winner"]==13255,"Changed original")
            old["native"] = proof[key]["native"]
        primary = read(root,"primary")["rows"]
        spec, = [s for s in primary if s.startswith(key+"-")]
        require(any(r["id"]==13255 and r["npcs"]==[9236] and r["samples"]==primary[spec]["full"]
                    for r in case["rows"]),"Wrong source or profile")
        best = now["bestDps"]
        change, = best["changes"]
        top = max(case["rows"],key=lambda x:x["dps"])
        require(old["revision"]==OLD and now==old | dict(revision=NEW)
                and now["visited"]==int(now["domainSize"])==now["scored"]==len(case["rows"])+1
                and now["domainExhausted"] and now["simulationFights"]==750*now["scored"]
                and proof[key]["winner"]==case["winner"]==top["id"] and change["item"]=={"id":top["id"]}
                and abs(top["dpsPerUnit"]-best["gain"])<1e-8 and abs(top["standardError"]-best["gainStandardError"])<1e-8,
                "Different search domain or ranking")
    for key,web in zip(("hunter","shaman"),read(root,"ui/forever-trueaim-dev"),strict=True):
        now = read(root,"after/"+key)
        require(web["foreignGuestHTTP"]==404 and web["spec"]==now["native"]["preset"] and now["native"]["gain"]>0
                and all(web.get(k)==v for k,v in now.items() if k not in ("domainSize","visited"))
                and len(web["rows"])==4 and {(r["lang"],r["width"]) for r in web["rows"]}==
                set(product(("en","ru"),(390,1440))),"Incomplete browser replay")
        for r in web["rows"]:
            shot = root/"ui"/f'forever-trueaim-{key}-{r["lang"]}-{r["width"]}.png'
            require(not r["errors"] and not r["clipped"] and not r["overflow"]
                    and shot.read_bytes().startswith(b"\x89PNG") and shot.stat().st_size>10000,"Bad UI evidence")
            require("DPS · Δ" in r["line"] and r["profileCaveat"] and r["primaryError"].startswith("± "),"Missing profile warning")
    coverage(root,domain,write,items=771,placements=1968,previous=PREVIOUS)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("--write",action="store_true")
    args=parser.parse_args()
    audit(args.root,args.write)
    print("PASS")
