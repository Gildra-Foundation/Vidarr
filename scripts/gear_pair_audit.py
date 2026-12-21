"""Reconcile measured proc effects against saved comparisons and full DEV searches."""
from itertools import product

from gear_regen_audit import pinned, read, require
from gear_shield_audit import NEW as OLD
from gear_terrace_audit import class_controls, ENGINE

NEW = "fbd9347aac0a118bf143a9ecd675a4d6a44c11de"
EFFECT = "9d41fb062cec6ed1998a20ab24d83f02e7c7772e"
IDS = {"corruption":14576,"soul":13408,"clean":0}
SPECS = ("rogue-combat","warrior-fury","paladin-retribution")


def measured(root):
    pinned(root/"release.json","fb2c3816521a2c4e851a650e1af2e6b60f6e5ea74da0828596415b6d14764165")
    pinned(root/"isolated.json","1aef672160f76f82efe1a503034750dfbcc1343e5c8825dfb11069e64493d568")
    pinned(root/"sets.json","8aea319e6ec43ebf6dcb05b3fce1ea6157db1760b7f271987281e1920e730116")
    old, new = read(root,"release"),read(root,"isolated")
    require(new["source"]==EFFECT and new["samples"]==750 and new["revision"]==ENGINE,"Wrong controls")
    for a,b in zip(old["rows"],new["rows"],strict=True):
        require(a["request"]==b["request"] and a["full"]==b["plain"],"Unrelated change")
        if b["spec"] in SPECS:
            require(b["dpsPerUnit"]>3*b["standardError"]>0,"Unconfirmed proc")
        else:
            require(b["identicalFights"]==750,"Unexpected proc")
    for r in read(root,"sets"):
        require(r["identicalFights"]==750 if r["id"]==6220 else r["dpsPerUnit"]>3*r["standardError"]>0,
                "Set comparator drift")
    return old,new


def browser(root,phase,ref):
    folder = root/"ui"
    sample = read(folder,phase)
    before = phase=="before"
    require([r["name"] for r in sample["runs"]]==list(IDS),"Missing case")
    for run in sample["runs"]:
        row = run["data"]
        swap = next(r for r in ref["swaps"] if r["old"]==IDS[run["name"]])
        best = row["bestDps"]
        change, = best["changes"]
        require(run["guestHTTP"]==404 and row["engineRevision"]==ENGINE and
                row["revision"]==(OLD if before else NEW) and row["effectRevision"]==(None if before else EFFECT)
                and change["oldItem"].get("id",0)==swap["old"] and change["item"]=={"id":280068}
                and row["slots"]==[14] and row["locations"]==["blackmaw-hold"] and row["domainExhausted"]
                and abs(best["gain"]-swap["dpsPerUnit"])<1e-7
                and abs(best["gainStandardError"]-swap["standardError"])<1e-7,"Changed replacement")
    shots = sample["shots"]
    require(len(shots)==12 and {(s["name"],s["lang"],s["width"]) for s in shots}==
            set(product(IDS,("ru","en"),(390,1440))),"Missing browser check")
    for s in shots:
        name = s["name"]
        saved = min(list(IDS).index(name)+1,2) if before else 0
        require(not s["errors"] and not s["overflow"] and s["saved"]==saved==len(s["labels"]) and
                s["scope"]==("old" if before and IDS[name] else None),"Wrong warning")
        for suffix in (("", "-compare") if name=="clean" else ("",)):
            path = folder/f'{phase}-{name}-{s["lang"]}-{s["width"]}{suffix}.png'
            require(path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"),"Missing screenshot")


def pools(root):
    total = 0
    for spec,zone in product(SPECS,("stratholme","scholomance")):
        name = spec+"-"+zone
        ref = read(root/"rank",name)
        job = read(root/"live",name)
        rows = ref["rows"]
        changed = [r["id"] for r in rows if r["release"]!=r["isolated"]]
        require(changed==[13408 if zone=="stratholme" else 14576],"Unexpected effect")
        ids = {r["id"] for r in rows}
        require(len(ids)==len(rows) and not ids.intersection(ref["rejected"]),"Duplicate or rejected item")
        total += len(ids)
        winner = max(rows,key=lambda r:r["isolated"]["dps"])
        best = job["bestDps"]
        change, = best["changes"]
        require(job["revision"]==NEW and job["effectRevision"]==EFFECT and job["foreignGuestHTTP"]==404
                and job["slots"]==[14] and job["locations"]==[zone] and job["domainExhausted"]
                and job["visited"]==int(job["domainSize"]) and job["scored"]==len(rows)+1
                and job["simulationFights"]==750*job["scored"] and best["copper"]==0
                and change["item"]["id"]==winner["id"] and change["acquisition"]=="loot"
                and abs(best["dps"]-winner["isolated"]["dps"])<1e-7
                and abs(best["gain"]-winner["isolated"]["dpsPerUnit"])<1e-7,"Wrong pool result")
    require(total==47,"Incomplete pools")


def audit(root,previous):
    old,new = measured(root)
    browser(root,"before",old)
    browser(root,"after",new)
    pools(root)
    class_controls(root,NEW)
    for phase in ("before","after","final"):
        snap = read(root,"smoke-"+phase)
        expected = previous if phase=="before" else previous | dict(
            webImage="wowarcana-dev-web:fa554b165",foreverWorker=NEW)
        require(snap==expected | {"checkedAt":snap["checkedAt"]},"Pair DEV regression")
        previous = snap
    return previous
