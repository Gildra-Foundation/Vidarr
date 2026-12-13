"""Validate conditional main-hand evidence, unchanged full searches and browser regressions."""
from collections import defaultdict
from itertools import product
import json

from gear_acceptance import confirmed
from gear_regen_audit import pinned, read, require
from gear_swine_audit import NEW as OLD, ENGINE
from gear_utility_audit import coverage

NEW = "1d08781f810716e61ee92efef247993301f08a6d"
PREVIOUS = (
    ("forever-coverage","63468d8eff1848895c1bb6968faf5e6da2b7e92a364ee0d057a9e99e80943ed1"),
    ("remaining","039b095e0e375ea29c650aa61f4fc5a16466d1cd7478e625da68bfa39cd23cd3"),
)
HASHES = {
    "armor.json":"c237855a1c5d6a237c0c03d85cb2f957031066e231bf96b64115598ceee38538",
    "casts.json":"225bc1491b23f3ec4a992c3f1200e370f6b9feeab008e500ec26ca9a7dff533e",
    "complete.json":"c01c66613100f0219716790bb65450ef054c05b4348b762df24676b0252c202c",
    "events.jsonl":"4eb2dccd690b2e06f320a5f980d3fae6590b840e3f0d5da99fc44f5f43697048",
    "native.jsonl":"29796078e1e7a54966f5d17ea061c0e242dc697d58068a256197eaf52717edec",
    "preview.json":"4b562652fc4d9574375c3010baec0fecd39d963691a825c5633e6d87a2d76cd7",
    "priest.json":"46f91165d290c40087b281b754b6da5ccd6a9b8907bbdccea074527553714a7d",
    "table.json":"b3fff28fc81aa44d8a90c11220a8d50ed1b479618476ad57f2e768e1099b3859",
}


def controls(root):
    def records(key):
        return {(r["spec"],r["id"]):r for r in map(json.loads,(root/key).read_text().splitlines())}
    primary,native = records("events.jsonl"),records("native.jsonl")
    require(len(primary)==78 and len(native)==35,"Missing source controls")
    domain = measured(root,primary,native,33)
    active = {i for (_,i),r in primary.items() if r["main"] and r["full"]!=r["stripped"]}
    require(len(domain)==15 and active==set(domain),"Missing positive controls")
    casts = read(root,"casts")
    require(len(casts)==12 and sum(bool(r["full"]["damage"]) for r in casts)==10
            and not any(r["clean"]["damage"] or r["id"] in domain for r in casts),"Unverified spell cases")
    return domain


def audit(root,write=False):
    for name,sha in HASHES.items():
        pinned(root/name,sha)
    domain = controls(root)
    searches(root,OLD,NEW)
    coverage(root,domain,write,items=826,placements=2160,previous=PREVIOUS)


def measured(root,primary,native,count):
    matrix = {(r["spec"],r["id"]):r for r in read(root,"matrix")}
    require(len(matrix)==count and set(matrix)==set(native) - {k for k,v in native.items() if "excluded" in v},"Incomplete rotations")
    domain = defaultdict(list)
    for spec,i,item,row,trial,after in read(root,"table")["rows"]:
        a,b,c = primary[spec,i],native[spec,i],matrix[spec,i]
        require(a["main"]==b["attempts"]==0 and a["full"]==a["stripped"] and a["samples"]==b["starts"]==750
                and a["item"]==item==b["item"] and row==b["row"] and trial==b["trial"]
                and b["after"]==after==b["observed"]==b["restored"] and c["result"]["noMeleeAttacks"]
                and c["result"]["changes"]=={"main_hand":i} and abs(c["result"]["dps"]-b["dps"])<1e-8,
                "Unverified trigger translation")
        domain[i].append(f'{spec} / main_hand / {c["race"]}')
    return domain


def searches(root,previous,current):
    preview = read(root,"preview")
    require(preview==read(root,"replay") and len(preview)==4,"Incomplete replay")
    for key,case in read(root,"complete")["cases"].items():
        old,now = (read(root/step,key) for step in ("before","after"))
        best = old["bestDps"]
        change, = best["changes"]
        winner = max(case["rows"],key=lambda r:r["dps"])
        require(old["revision"]==previous and now==old | dict(revision=current) and old["engineRevision"]==ENGINE
                and old["domainExhausted"] and old["slots"]==[14] and old["locations"]==[key]
                and old["scored"]==len(case["rows"])+1==int(old["domainSize"])==old["visited"]
                and old["simulationFights"]==750*old["scored"] and confirmed(best,old["baselineDps"],0)
                and change["item"]=={"id":winner["id"]} and change["oldItem"]=={"id":6220}
                and abs(best["gain"]-winner["dpsPerUnit"])<1e-8 and abs(best["dps"]-winner["dps"])<1e-8
                and preview[key]["winner"]==winner["id"],"Ranking drift")
    web, = read(root,"ui/forever-mainhand-dev")
    require(web["revision"]==current and web["foreignGuestHTTP"]==404 and web["native"]["noMeleeAttacks"]
            and web["native"]["gain"]<0 and len(web["rows"])==4 and
            {(r["lang"],r["width"]) for r in web["rows"]}==set(product(("en","ru"),(390,1440))),
            "Incomplete browser regression")
    for r in web["rows"]:
        warning = "В примере ForeverSims DPS ниже" if r["lang"]=="ru" else "DPS drops in the ForeverSims preset"
        require(not r["errors"] and not r["clipped"] and not r["overflow"] and r["summary"]==warning
                and "DPS · Δ" in r["line"] and r["profileCaveat"] and r["primaryError"].startswith("± "),"Bad comparison")
        for suffix in ("","-closed"):
            shot = root/"ui"/f'forever-mainhand-paired-{r["lang"]}-{r["width"]}{suffix}.png'
            require(shot.read_bytes().startswith(b"\x89PNG") and shot.stat().st_size>10000,"Bad UI evidence")
