"""Cross-check defensive drops, both warrior factions and all six DEV pools."""
from collections import defaultdict
from itertools import product
from math import isclose

from gear_crowd_audit import NEW as OLD
from gear_regen_audit import read, require, pinned
from gear_utility_audit import coverage

NEW = "3211602390f9a4b161ebe4c19995aeb39ce0c777"
PREVIOUS = (("forever-coverage","6128e7aa968d34d54f75fa40473ec08d30994dc3aa75be1ccda53c69f10f2394"),("remaining","34d532c87180121fe57ebdd72656cfaaf706a8bad24af359ea4562ef756632d9"))
ORC = "warrior-fury-orc-control"
CASES = {
    "mage-fire-6629":(6629,3,"wailing-caverns",None),
    "rogue-combat-6629":(6629,3,"wailing-caverns",6449),
    "warrior-fury-6629":(6629,3,"wailing-caverns",6449),
    "warrior-fury-6907":(6907,4,"blackfathom-deeps",None),
    "buckler":(5443,15,"the-deadmines",5192),
    "olaf":(9404,15,"uldaman",9401),
}


def controls(root):
    pinned(root/"native-hide.json","659781e60954fb0cefa02583c15bd6345b66b7feca072926d32c555a0c90fa59")
    measured = read(root,"native-hide")["rows"]
    domain = defaultdict(list)
    rows = {}
    for spec in sorted({s[0] for s in measured}):
        profile = read(root/"profiles",spec)
        require(not profile["skipped"],"Unexpected defensive exclusion")
        for r in profile["rows"]:
            rows[spec,r["id"]] = r
    require(sorted([s,i,r["slot"],r["row"],r["trial"],r["after"]] for (s,i),r in rows.items())
            ==measured and len(rows)==10,"Different defensive measurements")
    for spec,i in (("warrior-fury",5443),(ORC,9404)):
        row, = read(root/"profiles","shield-"+spec)["rows"]
        require(row["id"]==i and row["slot"]=="off_hand" and row["sources"]==
                ([["uldaman",6908]] if i==9404 else [["the-deadmines",3586]]),"Wrong shield faction")
        rows[spec,i] = row
    spells = {5443:1291908,9404:12438,6629:1291698,6907:1292692}
    for (spec,i),r in rows.items():
        require(r["spec"]==spec and r["samples"]==r["nativeSamples"]==750 and r["sources"]
                and r["effects"]==[spells[i]] and r["primary"]==r["stripped"]
                and r["after"]==r["diagnostic"]==r["injected"],"Different defensive scores")
        race = {"druid-balance":"Night Elf","shaman-elemental":"Dwarf",ORC:"Orc"}.get(spec,"Human")
        domain[i].append(f'{spec} / {r["slot"]} / {race}')
    a = read(root,"armor")
    require(a["field"]==a["ordinary"]==a["bonus"]==40 and a["fullScores"]==a["minusBonusScores"]
            ==a["minusOrdinaryScores"]==rows["warrior-fury",6907]["primary"],"Different armor channels")
    events = read(root,"events")
    require(len(events)==6 and {(r["id"],r["mode"]) for r in events}
            ==set(product((6907,6629),("physical","fire","none"))),"Missing attack controls")
    for r in events:
        full = r["full"]
        require(full==r["stripped"] and (full["enemyDamage"]>0 if r["mode"]!="none" else
                full["enemyDamage"]==full["taken"]==0 and full["scores"]==rows["warrior-fury",r["id"]]["primary"]),
                "Changed incoming damage")
    for name in ("hide","shield"):
        preview = read(root,name+"-preview")
        require(preview==read(root,name+"-replay") and set(preview)=={k for k in CASES
                if (CASES[k][1]==15)==(name=="shield")},"Different vacant previews")
        for k,n in preview.items():
            i = CASES[k][0]
            r = rows[n["preset"],i]
            require(n["emptySlots"]==[r["slot"]] and n["changes"]=={r["slot"]:i}
                    and n["dps"]==r["nativeDps"] and n["noIncomingMelee"] and
                    (n["gain"]>1.96*n["standardError"] if i==5443 else n["gain"]==n["standardError"]==0),
                    "Changed defensive comparison")
    return domain


def audit(root,write=False):
    domain = controls(root)
    for k,(i,index,zone,winner) in CASES.items():
        old = read(root/"before",k)
        pool = read(root/"rank",k)
        best = old["bestDps"]
        rows = {r["id"]:r for r in pool["rows"]}
        require(old["revision"]==OLD and old["foreignGuestHTTP"]==404 and old["slots"]==[index]
                and old["locations"]==[zone] and old["domainExhausted"] and old["scored"]==len(rows)+1
                and old["visited"]==int(old["domainSize"])==len(rows)+1+len(pool["rejected"])
                and old["simulationFights"]==750*old["scored"] and old["baselineDps"]==pool["baseline"]
                and pool["winner"]==winner and i in rows,"Wrong defensive search pool")
        if winner is None:
            require(not best["changes"] and best["gain"]==0 and "native" not in old
                    and all(r["identicalFights"]==750 for r in rows.values()),"False defensive upgrade")
        else:
            swap, = best["changes"]
            require(swap["item"]["id"]==max(rows,key=lambda j:rows[j]["dps"])==winner and swap["oldItem"]=={}
                    and isclose(best["gain"],rows[winner]["dpsPerUnit"]) and best["gain"]>1.96*best["gainStandardError"],
                    "Changed defensive winner")
        require(read(root/"after",k)==old|dict(revision=NEW),"Different live ranking")
    cases = (("armor","warrior-fury-6907"),("olaf","olaf"))
    for (state,key),web in zip(cases,read(root,"ui/forever-defense-pools-dev"),strict=True):
        job = read(root/"after",key)
        require(all(web.get(k)==v for k,v in job.items() if k not in ("domainSize","visited","effectRevision"))
                and len(web["rows"])==4 and {(r["lang"],r["width"]) for r in web["rows"]}
                ==set(product(("ru","en"),(390,1440))),"Missing browser results")
        for r in web["rows"]:
            shot = root/"ui"/f'forever-defense-pools-{state}-{r["lang"]}-{r["width"]}.png'
            require(not r["errors"] and not r.get("clipped") and not r["overflow"]
                    and shot.read_bytes().startswith(b"\x89PNG") and shot.stat().st_size>5000
                    and ("Δ" in r["line"])==(state=="olaf"),"Bad defensive screenshot")
    coverage(root,domain,write,items=875,placements=2415,previous=PREVIOUS)
