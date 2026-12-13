"""Reconcile two slots per item, a statless ring and complete dungeon rankings."""
from collections import defaultdict
from itertools import product

from gear_force_audit import NEW as OLD
from gear_regen_audit import pinned, read, require
from gear_utility_audit import coverage

NEW = "bc4365fded4aa282423a407aa5895557b7c314a8"
PREVIOUS = (
    ("forever-coverage","48817a95753ec78783753084a3fe1d33dbae62e933eb00625cda9fe1b30d6c0a"),
    ("remaining","31d5465928654cc74fa1f1021df58a35007be5b76e0472d19fe7b0d147db4b22"),
)
SPELLS = {273820:[1292574,1292575],273643:[1292252],274152:[1293306],274641:[1294617]}
ZONES = {273820:"the-stockade",273643:"shadowfang-keep",274152:"razorfen-kraul",274641:"zul-farrak"}


def controls(root):
    pinned(root/"table.json","3c33c5a8c3f683f17a710417d5eaec9a363bdd7a74d0a8061780fb616adbeeee")
    table = read(root,"table")
    samples,empty = [],[]
    domain = defaultdict(list)
    preview = read(root,"preview")
    require(len(preview)==8 and preview==read(root,"replay"),"Different vacant swaps")
    for spec in sorted({s[0] for s in table["rows"]}):
        profile = read(root/"profiles",spec)
        require(not profile["skipped"] and len(profile["rows"])==8,"Missing control measurements")
        for r in profile["rows"]:
            i,slot = r["id"],r["slot"]
            require(r["spec"]==spec and r["samples"]==r["nativeSamples"]==750
                    and ZONES[i] in {v[0] for v in r["sources"]} and r["effects"]==SPELLS[i]
                    and r["primary"]==r["stripped"] and r["after"]==r["diagnostic"]==r["injected"],
                    "Changed control comparison")
            if i==273820:
                empty.append([spec,slot,r["primary"],r["primary"]])
            if spec in ("rogue-combat","mage-fire") and slot.endswith("2"):
                n = preview[f"{spec}-{i}"]
                require(n["emptySlots"]==[slot] and n["changes"]=={slot:i} and n["dps"]==r["nativeDps"]
                        and n["unmodeledUtilitySpells"]==SPELLS[i] and n["noIncomingMelee"]
                        and (i!=273820 or n["gain"]==n["standardError"]==0),"Wrong vacant comparison")
            samples.append([spec,i,slot,r["item"],r["row"],r["trial"],r["after"]])
            race = {"druid-balance":"Night Elf","shaman-elemental":"Dwarf"}.get(spec,"Human")
            domain[i].append(f"{spec} / {slot} / {race}")
    require(sorted(samples)==table["rows"] and len(samples)==72 and len(empty)==18
            and sorted(empty)==sorted(read(root,"empty")),"Changed placement or ring baseline")
    return domain


def rankings(root):
    for spec,i in product(("rogue-combat","mage-fire"),SPELLS):
        key = f"{spec}-{i}"
        old = read(root/"before",key)
        pool = read(root/"rank",key)
        best = old["bestDps"]
        expected = old|dict(revision=NEW)
        rows = {r["id"]:r for r in pool["rows"]}
        require(old["revision"]==OLD and old["foreignGuestHTTP"]==404 and old["slots"]==[11 if i==273820 else 13]
                and old["locations"]==[ZONES[i]] and old["domainExhausted"] and old["scored"]==len(rows)+1
                and old["visited"]==int(old["domainSize"])==len(rows)+2
                and old["simulationFights"]==750*old["scored"] and old["baselineDps"]==pool["baseline"]
                and len(pool["rejected"])==1 and i in rows,"Different loot pool")
        if spec=="rogue-combat":
            require(pool["winner"] is None and not best["changes"] and best["gain"]==0 and "native" not in old
                    and all(r["identicalFights"]==750 for r in rows.values()),"False upgrade")
        else:
            swap, = best["changes"]
            winner = 273806 if i==273820 else i
            require(pool["winner"]==swap["item"]["id"]==max(rows,key=lambda j:rows[j]["dps"])==winner
                    and abs(best["gain"]-rows[winner]["dpsPerUnit"])<1e-8 and swap["oldItem"]=={}
                    and best["gain"]>1.96*best["gainStandardError"],"Changed winner")
            if winner==i:
                require(old["native"]=={"unsupported":True},"Different baseline")
                expected["native"] = read(root,"preview")[key]
        require(read(root/"after",key)==expected,"Different live result")


def audit(root,write=False):
    domain = controls(root)
    rankings(root)
    cases = (("ring","rogue-combat-273820"),("theka","mage-fire-274641"))
    for (state,key),web in zip(cases,read(root,"ui/forever-crowd-dev"),strict=True):
        job = read(root/"after",key)
        require(all(web.get(k)==v for k,v in job.items() if k not in ("domainSize","visited","effectRevision"))
                and len(web["rows"])==4 and {(r["lang"],r["width"]) for r in web["rows"]}
                ==set(product(("ru","en"),(390,1440))),"Missing browser results")
        for r in web["rows"]:
            shot = root/"ui"/f'forever-crowd-{state}-{r["lang"]}-{r["width"]}.png'
            require(not r["errors"] and not r.get("clipped") and not r["overflow"]
                    and shot.read_bytes().startswith(b"\x89PNG") and shot.stat().st_size>5000,
                    "Bad screenshot")
            if state=="ring":
                require("DPS" in r["line"] and "Δ" not in r["line"],"False comparison")
            else:
                require("DPS · Δ" in r["line"] and r["utilityNote"]
                        and r["bosses"]==["Тека Мученик" if r["lang"]=="ru" else "Theka the Martyr"],
                        "Missing boss or effect warning")
    coverage(root,domain,write,items=871,placements=2403,previous=PREVIOUS)
