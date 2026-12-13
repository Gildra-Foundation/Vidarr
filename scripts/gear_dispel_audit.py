"""Reconcile four items with unchanged stationary effects and explicit exclusions."""
from collections import defaultdict
from itertools import product
import json

from gear_relic_audit import NEW as OLD
from gear_regen_audit import pinned, read, require
from gear_terrace_audit import ENGINE
from gear_utility_audit import coverage

NEW = "91ed45dc92897aa42f17d8132967d13134da0ecd"
PREVIOUS = (
    ("forever-coverage","7b6de7c111f582601cbd1dff360334508836e8f276dd88a887f14c4922a50896"),
    ("remaining","6a93b441cc45967619d8176e96c02a85b25ca858fdc571866d3af3bfaadef6cb"),
)
HASHES = {
    "blocks.jsonl":"fa86354bd866223e9f1a0620e0fb5396f526645beb87fa2a3b43fa18abcab161",
    "complete.json":"3c1bb6b187bf1cd5be3e95a575dff165983948ed419648401aa8cbf7c3454471",
    "table.json":"8a1a58b064cea17e6e8255edd4ff7694434ee8af2d6ae5ccbb82a54e8e641f3e",
}


def controls(root):
    domain = defaultdict(list)
    table = read(root,"table")
    samples,skipped = [],[]
    for spec in sorted({s[0] for s in table["rows"]}):
        rows = read(root/"profiles",spec)
        skipped.extend(rows["skipped"])
        for r in rows["rows"]:
            require(r["spec"]==spec and r["samples"]==r["nativeSamples"]==750 and r["sources"]
                    and r["primary"]==r["stripped"] and r["after"]==r["diagnostic"]==r["injected"],
                    "Changed stationary samples")
            samples.append([spec,r["id"],r["slot"],r["item"],r["row"],r["trial"],r["after"]])
            race = {"druid-balance":"Night Elf","shaman-elemental":"Dwarf"}.get(spec,"Human")
            domain[r["id"]].append(f'{spec} / {r["slot"]} / {race}')
    require(sorted(samples)==table["rows"] and len(samples)==48 and skipped==[
        ["shaman-elemental",273293,"wrist","Unverified set definition or equipment"]],"Changed placements")
    events = [json.loads(v) for v in (root/"blocks.jsonl").read_text().splitlines()]
    require(len(events)==9 and all(v["full"]==v["clean"] and not v["full"]["damage"] and
            (v["full"]["enemyDamage"]>0)==(v["mode"]!="none") and
            (v["mode"]!="blocked" or v["full"]["blocks"]>0) for v in events),"Different incoming events")
    return domain


def audit(root,write=False):
    for name,sha in HASHES.items():
        pinned(root/name,sha)
    domain = controls(root)
    preview = read(root,"preview")
    require(preview==read(root,"replay") and len(preview)==4,"Different stationary results")
    for key,pool in read(root,"complete").items():
        old,now = (read(root/step,key) for step in ("before","after"))
        trial, = pool["rows"]
        best = old["bestDps"]
        expected = old | dict(revision=NEW)
        require(old["engineRevision"]==ENGINE and old["revision"]==OLD and old["foreignGuestHTTP"]==404
                and old["visited"]==int(old["domainSize"])==2+len(pool["rejected"]) and old["domainExhausted"]
                and old["scored"]==2 and old["simulationFights"]==1500 and trial["id"]==int(key)
                and abs(old["baselineDps"]-pool["baseline"])<1e-8 and abs(best["gain"]-trial["dpsPerUnit"])<1e-8
                and list(preview[key]["changes"].values())==[int(key)],"Wrong stationary search")
        if key=="273089":
            change, = best["changes"]
            require(old["native"]=={"unsupported":True} and change["item"]=={"id":273089}
                    and change["oldItem"]=={} and [s["npcId"] for s in change["sources"]]==[3670]
                    and preview[key]["unmodeledUtilitySpells"]==[1291758] and best["gain"]>1.96*best["gainStandardError"],
                    "Unexpected Cord recommendation")
            expected["native"] = preview[key]
        else:
            require(trial["identicalFights"]==750 and best["changes"]==[] and "native" not in old
                    and preview[key]["gain"]==0,"Zero gain suggestion")
        require(now==expected,"Changed recommendation")
    web, = read(root,"ui/forever-cord-dev")
    job = read(root,"after/273089")
    require(web["foreignGuestHTTP"]==404 and all(web.get(k)==v for k,v in job.items()
            if k not in ("domainSize","visited","effectRevision")) and len(web["rows"])==4
            and {(r["lang"],r["width"]) for r in web["rows"]}==set(product(("en","ru"),(390,1440))),
            "Incomplete Cord replay")
    for r in web["rows"]:
        shot = root/"ui"/f'forever-cord-cord-{r["lang"]}-{r["width"]}.png'
        require(not r["errors"] and not r["clipped"] and not r["overflow"] and "DPS · Δ" in r["line"]
                and r["primaryError"].startswith("± ") and shot.read_bytes().startswith(b"\x89PNG")
                and shot.stat().st_size>10000,"Bad Cord screenshot")
    coverage(root,domain,write,items=848,placements=2243,previous=PREVIOUS)
