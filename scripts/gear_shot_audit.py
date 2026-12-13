"""Validate ranged and saber trials, three wand upgrades and browser regressions."""
from collections import defaultdict
from itertools import product
import json

from gear_acceptance import confirmed
from gear_regen_audit import pinned, read, require
from gear_trigger_audit import NEW as OLD, ENGINE
from gear_utility_audit import coverage

NEW = "40fa3fad87541e79b6838d5c24258f8c28222cf6"
PREVIOUS = (
    ("forever-coverage","d9c58e131c1f85a7064cd700fb9f1c1d16f7c7b49f60b7f16675fa72e8f805e7"),
    ("remaining","c9959e746ce9daf436b942982653251088ae9144aa6864ad5c0abd91fb81986e"),
)
HASHES = {
    "events.jsonl":"951bd4c80c0bc195cdb28ea26a12f3eb98541ec742b8db918a4e27c44924d837",
    "native.jsonl":"6624e7afab51f90312cf86e6cdd58c3143ea0981bcb0aa5fdae2168054da2d61",
    "saber.jsonl":"af4b973e867db4257a7ddc9f0dce772e93b0a681451929ea751de010edee1bdc",
    "hit.json":"f447f668f6751e40a0257b435b4e481ca10118d7b3a69fa01fac57c7dabefaaa",
    "hit-control.json":"ae478c30697bc08dc9572fcd0654c2957bfb5bc7a5985be637c7a00277be91ac",
    "hunter.json":"e206cbe455eea1031153cbbabade02e15926b0528384a60984a4b4b7333a6e3a",
    "table.json":"63b85f42f215c8b02cdca88e7b00f58fe8f9cecadcce61062318a40af2d970b9",
    "complete.json":"ab89450842d5e1376d323461f4d12b7258ccefbc8296cdb07efac9f5605b6071",
}


def controls(root):
    def records(key):
        return {(r["spec"],r["id"]):r for r in map(json.loads,(root/key).read_text().splitlines())}
    primary = records("events.jsonl")
    native = records("native.jsonl") | records("saber.jsonl")
    preview = read(root,"preview")
    require(preview==read(root,"replay") and len(preview)==12,"Missing slot comparisons")
    matrix = {(r["spec"],r["id"]):r for r in preview}
    domain = defaultdict(list)
    require(len(primary)==18 and set(matrix)==set(native) and len(native)==12,"Unexpected placements")
    for spec,i,slot,item,row,trial,after in read(root,"table")["rows"]:
        a,b,c = primary[spec,i],native[spec,i],matrix[spec,i]
        hand = slot=="main_hand"
        result = c["result"]
        require(a["main" if hand else "ranged"]==b["attempts"]==0 and a["full"]==a["stripped"]
                and a["samples"]==b["starts"]==750 and a["item"]==item==b["item"] and row==b["row"]
                and trial==b["trial"] and after==b["restored"]==b["observed" if hand else "weak"]
                and result["noMeleeAttacks" if hand else "noRangedAttacks"] and result["changes"]=={slot:i}
                and result["emptySlots"]==([] if hand else ["ranged"]),"Unexpected attack")
        domain[i].append(f'{spec} / {slot} / {c["race"]}')
    require(len(domain)==5 and all(primary[k]["full"]!=primary[k]["stripped"] for k in primary.keys()-native.keys()),
            "Missing positive controls")
    return domain,matrix


def audit(root,write=False):
    for name,sha in HASHES.items():
        pinned(root/name,sha)
    domain,matrix = controls(root)
    cases = read(root,"complete")["cases"]
    require(len(cases)==3,"Three wand profiles required")
    for spec,case in cases.items():
        old,now = (read(root/step,spec) for step in ("before","after"))
        best = old["bestDps"]
        change, = best["changes"]
        winner, = case["rows"]
        native = matrix[spec,274425]["result"]
        require(old["revision"]==OLD and now==old | dict(revision=NEW,native=native)
                and old["engineRevision"]==ENGINE and old["native"]=={"unsupported":True}
                and native["gain"]>1.96*native["standardError"] and old["domainExhausted"]
                and old["slots"]==[16] and old["locations"]==["uldaman"] and old["scored"]==2
                and old["simulationFights"]==1500 and confirmed(best,old["baselineDps"],0)
                and change["item"]=={"id":274425} and change["oldItem"]=={} and winner["id"]==274425
                and [r["npcId"] for r in change["sources"]]==winner["npcs"]==[7023]
                and abs(best["gain"]-winner["dpsPerUnit"])<1e-8 and abs(best["dps"]-winner["dps"])<1e-8,
                "Unexpected wand ranking")
    web, = read(root,"ui/forever-wand-dev")
    job = read(root,"after/mage-fire")
    require(web["foreignGuestHTTP"]==404 and all(web.get(k)==v for k,v in job.items() if k not in ("domainSize","visited"))
            and len(web["rows"])==4 and {(r["lang"],r["width"]) for r in web["rows"]}==
            set(product(("en","ru"),(390,1440))),"Incomplete browser replay")
    for r in web["rows"]:
        shot = root/"ui"/f'forever-wand-wand-{r["lang"]}-{r["width"]}.png'
        require(not r["errors"] and not r["clipped"] and not r["overflow"] and "DPS · Δ" in r["line"]
                and r["primaryError"].startswith("± ") and shot.read_bytes().startswith(b"\x89PNG")
                and shot.stat().st_size>10000,"Bad UI evidence")
    coverage(root,domain,write,items=831,placements=2172,previous=PREVIOUS)
