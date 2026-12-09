"""Recheck both Dire Maul pools and the per-hit Force Imbued proof."""
from itertools import product
from math import isclose

from gear_lash_audit import NEW as OLD
from gear_regen_audit import read, require
from gear_utility_audit import coverage

NEW = "5ac40ab45336d71ce57c5ff5d2ed7bda5dbf7865"
PREVIOUS = (
    ("forever-coverage","43162f783b29635aa3fc4e15e39b4f3d009f29608300c32ace720bddf9484b43"),
    ("remaining","c92fcefb4277820257591afdcd819a51888f4dfe6b88ad591dd2781083608040"),
)


def controls(root):
    baseline = read(root,"baseline")
    require(len(baseline)==9 and all(r["before"]==r["after"] for r in baseline.values()),
            "Changed baseline")
    preview = read(root/"checked","preview")
    require(preview["changes"]=={"hands":18383} and preview["emptySlots"]==["hands"]
            and preview["preset"]=="warrior-fury" and preview["iterations"]==750,
            "Unexpected glove placement")
    data = read(root/"checked","events")
    require(data["score"]=="46cd1c80c742e697c26d2a73a2ace9c65130c79dd41a84ea9b3bbaa7edeafdf6"
            and data["gear"]["hands"]==18383 and data["row"]["stats"]==dict(armor=478,defense=7,stamina=14)
            and len(data["events"])==750 and all(a["casts"]==b["casts"]==b["hits"]+b["misses"]>0
                and b["damage"]==2*b["hits"]+b["crits"] for a,b in data["events"]),"Different arcane damage")
    primary = read(root/"checked","primary")
    require([r["spec"] for r in primary]==["warrior-fury","paladin-retribution"],"Missing glove profiles")
    for row,winner in zip(primary,[18349,18387],strict=True):
        spec = row["spec"]
        old = read(root/"before",spec)
        pool = read(root/"rank",spec)
        rows = {r["id"]:r for r in pool["rows"]}
        armor = row["armor"]
        require(row["after"]!=row["clone"] and armor["field"]==armor["bonus"]==armor["ordinary"]==80
                and row["after"]==armor["fullScores"]==armor["minusBonusScores"]==armor["minusOrdinaryScores"]
                and min(row["control"]["damage"][k] for k in ("27655","1302247"))>0,
                "Armor channel or source mismatch")
        require(old["revision"]==OLD and old["foreignGuestHTTP"]==404 and old["slots"]==[6]
                and old["locations"]==["dire-maul"] and old["domainExhausted"]
                and old["scored"]==old["visited"]==int(old["domainSize"])==len(rows)+1==9
                and old["simulationFights"]==6750 and old["baselineDps"]==pool["baseline"]
                and not pool["rejected"] and 18383 in rows,"Different glove pool")
        best = old["bestDps"]
        swap, = best["changes"]
        require(pool["winner"]==swap["item"]["id"]==max(rows,key=lambda j:rows[j]["dps"])==winner
                and isclose(best["gain"],rows[winner]["dpsPerUnit"]) and swap["oldItem"]=={}
                and best["gain"]>1.96*best["gainStandardError"] and old["native"]["gain"]>0,
                "Different glove recommendation")


def audit(root,write=False):
    controls(root)
    for name in ("primary","events","preview"):
        require(read(root/"checked",name)==read(root/"replay",name),"Changed Force Imbued result")
    for spec in ("warrior-fury","paladin-retribution"):
        require(read(root/"after",spec)==read(root/"before",spec)|dict(revision=NEW),"Different DEV gloves")
    web, = read(root,"ui/forever-gloves-dev")
    job = read(root,"after/warrior-fury")
    require(all(web.get(k)==v for k,v in job.items() if k not in ("domainSize","visited","effectRevision"))
            and len(web["rows"])==4 and {(r["lang"],r["width"]) for r in web["rows"]}
            ==set(product(("ru","en"),(390,1440))),"Missing browser results")
    for r in web["rows"]:
        shot = root/"ui"/f'forever-gloves-accuracy-{r["lang"]}-{r["width"]}.png'
        require(not r["errors"] and not r["clipped"] and not r["overflow"] and "DPS · Δ" in r["line"]
                and r["bosses"]==["Иллиана Воронья Ольха" if r["lang"]=="ru" else "Illyanna Ravenoak"]
                and shot.read_bytes().startswith(b"\x89PNG") and shot.stat().st_size>10000,
                "Bad Dire Maul screenshot")
    coverage(root,{18383:["warrior-fury / hands / Human"]},write,items=867,placements=2331,previous=PREVIOUS)
