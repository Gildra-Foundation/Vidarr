"""Reconcile health exclusions, both defensive slots and full dungeon searches."""
from collections import defaultdict
from itertools import product

from gear_trinket_audit import NEW as OLD, SPECS
from gear_regen_audit import pinned,read,require
from gear_utility_audit import coverage

NEW = "ec14af78bae91b85818136e92f1743e9590b52c2"
PREVIOUS = (
    ("forever-coverage","021d4b2d29b52a74006502cacea589fcdc9326015f6d7f53ed228dbf6701d2a3"),
    ("remaining","7547d9ddc05abe553b7ffd776e61546a6ebae1a9c3a822d470a60b396181f6e5"),
)
SPELLS = {1447:[18826],280060:[1315844],280065:[1315849]}


def controls(root):
    pinned(root/"table.json","535091e7bfd27eae422b174017be86850ea6f1b3eac888851b17df17d9d742a8")
    table = read(root,"table")
    samples,excluded = [],[]
    domain = defaultdict(list)
    preview = read(root,"preview")
    for spec in sorted({s[0] for s in table["rows"]}):
        profile = read(root/"profiles",spec)
        health = read(root/"health",spec)
        require(not profile["skipped"] and len(health)==4 and len(profile["rows"])==6,"Missing measurements")
        for r in profile["rows"]:
            i,slot = r["id"],r["slot"]
            require(r["spec"]==spec and r["samples"]==r["nativeSamples"]==750 and r["sources"]
                    and r["primary"]==r["stripped"] and r["after"]==r["diagnostic"]==r["injected"]
                    and r["effects"]==SPELLS[i],"Invalid defensive comparison")
            if i!=280060:
                h, = [v for v in health if v[:2]==[i,slot]]
                require(h[2]==h[4]==750 and h[6:]==[True,True,r["primary"],r["after"]],"Health probe mismatch")
                if h[3] or h[5]:
                    excluded.append([spec,i,slot,h[3],h[5]])
                    continue
            key = f"{spec}-{i}-{slot}"
            native = preview[key]
            require(native["dps"]==r["nativeDps"] and native["changes"]=={slot:i} and native["emptySlots"]==[]
                    and native["noIncomingMelee"] and native["unmodeledUtilitySpells"]==SPELLS[i]
                    and native.get("unmodeledHealthPer5")== (12 if i==1447 else None),"Missing limitations")
            if spec in SPECS and slot.endswith("2"):
                empty = preview[key+"-empty"]
                require(empty["emptySlots"]==[slot] and empty["dps"]==native["dps"],"Different vacant result")
            samples.append([spec,i,slot,r["item"],r["row"],r["trial"],r["after"]])
            race = {"druid-balance":"Night Elf","shaman-elemental":"Dwarf"}.get(spec,"Human")
            domain[i].append(f"{spec} / {slot} / {race}")
    require(sorted(samples)==table["rows"] and len(samples)==26 and len(preview)==30
            and excluded==read(root,"excluded") and len(excluded)==28,"Changed defensive coverage")
    return domain


def rankings(root,after=False):
    for spec,i in product(SPECS,(1447,280060)):
        key = f"{spec}-{i}"
        old = read(root/"before",key)
        pool = read(root/"rank",key)
        best = old["bestDps"]
        expected = old|dict(revision=NEW)
        rows = {r["id"]:r for r in pool["rows"]}
        require(old["revision"]==OLD and old["foreignGuestHTTP"]==404 and old["slots"]==[11 if i==1447 else 13]
                and old["locations"]==["zul-farrak" if i==1447 else "blackmaw-hold"]
                and old["domainExhausted"] and old["scored"]==len(rows)+1
                and old["visited"]==int(old["domainSize"])==len(rows)+2
                and old["simulationFights"]==750*old["scored"] and old["baselineDps"]==pool["baseline"]
                and len(pool["rejected"])==1 and i in rows,"Different loot pool")
        if i==1447:
            require(pool["winner"] is None and not best["changes"] and best["gain"]==0 and "native" not in old
                    and all(r["identicalFights"]==750 for r in rows.values()),"Wrong ring upgrade")
        else:
            swap, = best["changes"]
            require(pool["winner"]==swap["item"]["id"]==max(rows,key=lambda j:rows[j]["dps"])==280065
                    and abs(best["gain"]-rows[280065]["dpsPerUnit"])<1e-8 and swap["oldItem"]=={}
                    and best["gain"]>1.96*best["gainStandardError"] and old["native"]=={"unsupported":True},
                    "Wrong healing trinket winner")
            if spec=="rogue-combat":
                expected["native"] = read(root,"preview")[spec+"-280065-trinket2-empty"]
        if after:
            require(read(root/"after",key)==expected,"Different live defensive result")


def audit(root,write=False):
    domain = controls(root)
    rankings(root,True)
    require(read(root,"preview")==read(root,"replay"),"Different defensive replay")
    pages = read(root,"ui/forever-behemoth-dev")
    require(len(pages)==2 and {p["spec"] for p in pages}==set(SPECS),"Missing browser control")
    for page in pages:
        spec = page["spec"]
        job = read(root/"after",spec+"-280060")
        require(all(page.get(k)==v for k,v in job.items() if k not in ("domainSize","visited","effectRevision"))
                and len(page["rows"])==4 and {(r["lang"],r["width"]) for r in page["rows"]}
                ==set(product(("ru","en"),(390,1440))),"Missing browser result")
        for r in page["rows"]:
            shot = root/"ui"/f'forever-behemoth-{spec}-{r["lang"]}-{r["width"]}.png'
            require(not r["errors"] and not r["clipped"] and not r["overflow"]
                    and ("DPS · Δ" in r["line"])==(spec=="rogue-combat")
                    and shot.read_bytes().startswith(b"\x89PNG") and shot.stat().st_size>10000,
                    "Bad defensive screenshot")
    coverage(root,domain,write,items=861,placements=2319,previous=PREVIOUS)
