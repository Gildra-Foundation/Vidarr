"""Verify the four off-hand pools, attack conditions and fresh class runs."""
from itertools import product
import json

from gear_acceptance import confirmed
from gear_hybrid_audit import NEW as OLD
from gear_regen_audit import pinned, read, require
from gear_terrace_audit import class_controls, ENGINE
from gear_utility_audit import coverage

NEW = "6bf06f8815ca0e2707475eeb573437d15569af8b"
PREVIOUS = (
    ("forever-coverage","05b5af62a95c0b0058ba7e01441659c421d3e81277b767b56d28cd03fa10dcb5"),
    ("remaining","6971304f6979a2033ca59a800a5ccee7c76ee8824e2ddc1cfd5915a5c8b40d43"),
)
HASHES = {
    "events.jsonl":"a155df69f1d51c018db51afc648e36234ce749443ad46606291aa1330f23f1cf",
    "native.jsonl":"75f11ae3e40b0ce3d82c84c477283c52b4246b23409df348f0478fa1685d0a96",
    "preview.json":"7085713a7165cb296427df0653e69f7a014b8857fc483a85081ccf8f59e63bfd",
    "complete.json":"8d527d518d86d385085652a89f6179a518f2801deafb60cfc79150c19303a301",
    "table.json":"67b884e427f6cb9ea6342812af3173d9b5ce17815dc7d0528afc90b586f9dc50",
}


def controls(root):
    events = {(r["spec"],r["id"],r["attacking"]):r for r in map(json.loads,(root/"events.jsonl").read_text().splitlines())}
    native = {r["id"]:r for r in map(json.loads,(root/"native.jsonl").read_text().splitlines())}
    require(len(events)==9 and len(native)==4,"Incomplete off-hand measurements")
    for spec in ("rogue-combat","warrior-fury"):
        active = events[spec,17738,False]
        require(active["full"]["damage"]["21952"]>0 and not active["clean"]["damage"],"No poison")
    domain = {}
    for spec,i,item,row,trial,after in read(root,"table")["rows"]:
        quiet,r = events[spec,i,False],native[i]
        require(quiet["full"]==quiet["clean"] and quiet["full"]["enemyDamage"]==0 and not quiet["full"]["damage"]
                and quiet["item"]==item==r["item"] and row==r["row"] and trial==r["trial"]
                and after==r["full"]==r["restored"]==r["observed"] and r["starts"]==750
                and (r["attempts"]==0)==(i==17738),"Unexpected off-hand contribution")
        if i!=17738:
            active = events[spec,i,True]
            require(active["full"]["blocks"]>0 and active["full"]["enemyDamage"]>0 and active["full"]["damage"]
                    and not active["clean"]["damage"],"No shield effect")
        domain[i] = [f"{spec} / off_hand / Human"]
    return domain


def audit(root,write=False):
    for name,sha in HASHES.items():
        pinned(root/name,sha)
    domain = controls(root)
    preview = read(root,"preview")
    require(preview==read(root,"replay") and len(preview)==4,"Different off-hand replay")
    for key,case in read(root,"complete")["cases"].items():
        old,now = (read(root/step,key) for step in ("before","after"))
        best = old["bestDps"]
        change, = best["changes"]
        winner = max(case["rows"],key=lambda r:r["dps"])
        demo = preview[key]["native"]
        require(old["revision"]==OLD and now==old | dict(revision=NEW) and old["engineRevision"]==ENGINE
                and old["domainExhausted"] and old["slots"]==[15] and old["locations"]==[key]
                and old["scored"]==len(case["rows"])+1==int(old["domainSize"])-1==old["visited"]-1
                and old["simulationFights"]==750*old["scored"] and confirmed(best,old["baselineDps"],0)
                and change["item"]=={"id":winner["id"]} and change["oldItem"]=={}
                and abs(best["gain"]-winner["dpsPerUnit"])<1e-8 and abs(best["dps"]-winner["dps"])<1e-8
                and demo["changes"]["off_hand"] in domain and demo["emptySlots"]==["off_hand"]
                and preview[key]["duplicate"]==(6220 if key=="maraudon" else 22384),"Changed off-hand ranking")
    web, = read(root,"ui/forever-offhand-dev")
    job = read(root,"after/scarlet-monastery")
    require(web["foreignGuestHTTP"]==404 and all(web.get(k)==v for k,v in job.items() if k not in ("domainSize","visited"))
            and len(web["rows"])==4 and {(r["lang"],r["width"]) for r in web["rows"]}==
            set(product(("en","ru"),(390,1440))),"Incomplete browser replay")
    for r in web["rows"]:
        shot = root/"ui"/f'forever-offhand-scarlet-{r["lang"]}-{r["width"]}.png'
        require(not r["errors"] and not r["clipped"] and not r["overflow"] and "DPS · Δ" in r["line"]
                and r["primaryError"].startswith("± ") and shot.read_bytes().startswith(b"\x89PNG")
                and shot.stat().st_size>10000,"Bad UI evidence")
    class_controls(root,NEW)
    coverage(root,domain,write,items=839,placements=2190,previous=PREVIOUS)
