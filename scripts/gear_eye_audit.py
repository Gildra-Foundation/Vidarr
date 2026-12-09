"""Reconcile nine dungeon searches, counting only validated effect scenarios."""
from itertools import product
from math import isclose

from gear_regen_audit import read, require
from gear_utility_audit import coverage

OLD = "97e4b5a693337d2ae1b63bd9c90c7d1a77a068ae"
NEW = "906c5d3dc8990d118cf88864e87c27c695132c40"
WEB = "wowarcana-dev-web:" + NEW[:9]
EFFECTS = ("9d41fb062cec6ed1998a20ab24d83f02e7c7772e", "25715669b6084b513abc518950a487d22ebcf9bd")
PREVIOUS = (("forever-coverage","a9c448ceb48cb3fca1a990b21b737643600ef78ebb979e9b4477cc3ff6375663"),
            ("remaining","855deac88a3ef251a79d57cb043ca6c2828b460ec8875df1af3d5a0f9816ef18"))
PARTIAL = {3456,9492,11808,13353,13382}
EYE = 273840


def audit(root, write=False):
    domain = {}
    traits = read(root,"traits")
    require(set(traits) == {"5198","18354","276743"}, "Missing conditional items")
    for i in PARTIAL | {EYE,5198,18354,276743}:
        key = str(i)
        local = read(root/"swaps",key)
        slot, = local["changes"]
        rank = read(root/"pool",key)
        require(local["changes"][slot] == i and local["iterations"] == 750
                and rank["spec"] == local["preset"] and i in {r["id"] for r in rank["rows"]},
                "Wrong swap " + key)
        if i in PARTIAL:
            row = read(root/"activation","warrior-fury-"+key)
            require(local["onUseExcluded"] and local["unmodeledUtilitySpells"] and
                    row["measured"]["full"] == row["measured"]["stripped"] == row["measured"]["actual"]
                    and row["native"]["dps"] == local["dps"], "Unverified activation")
        else:
            domain[i] = [f'{local["preset"]} / {slot} / Human']
            if i != EYE:
                require(local["gain"] == traits[key]["gain"] and local[traits[key]["condition"]]
                        and traits[key]["profile"] == local["preset"], "Wrong condition")
        before, after = [read(root/phase,key) for phase in ("before","after")]
        for job, rev, marker in zip((before,after),(OLD,NEW),EFFECTS):
            require(job["revision"]==rev and job["effectRevision"]==marker and job["foreignGuestHTTP"]==404
                    and job["domainExhausted"] and job["visited"]==int(job["domainSize"])
                    and job["simulationFights"]==750*job["scored"] and job["scored"]==len(rank["rows"])+1
                    and isclose(job["baselineDps"],rank["baseline"]), "Incomplete search "+key)
        best = after["bestDps"]
        candidates = [r for r in rank["rows"] if r["dpsPerUnit"] > 1.96*r["standardError"]]
        winner = max(candidates, key=lambda x:x["dps"], default=None)
        if winner:
            require([c["item"]["id"] for c in best["changes"]]==[winner["id"]]
                    and isclose(best["dps"],winner["dps"]) and isclose(best["gainStandardError"],winner["standardError"]),
                    "Wrong winner "+key)
        else:
            require(not best["changes"] and best["gain"]==0, "Unconfirmed gain "+key)
        if i == EYE:
            require(not before["bestDps"]["changes"] and winner and winner["id"]==i
                    and after["native"]==local and local["gain"]>1.96*local["standardError"],
                    "Missing Eye recommendation")
        else:
            require(before["bestDps"] == best, "Unexpected ranking change "+key)
    for spec,active in (("warrior-fury",False),("rogue-combat",True)):
        row = read(root/"activation",spec+"-13353")
        for stage,on in (("measured",active),("changed",not active)):
            r = row[stage]
            damage, = r["metrics"]["pets"]
            require((damage>0 if on else damage==0) and r["actual"]==r["full"]
                    and (r["full"]!=r["stripped"])==on, "Invalid skeleton control")
    classes = list((root/"classes").glob("*.json"))
    require(len(classes)==9 and len({p.stem.split("-")[0] for p in classes})==9,"Missing class")
    for path in classes:
        r = read(path.parent,path.stem)
        base = r["observed"]
        require(r["spec"]==path.stem and r["samples"]==(750 if path.stem=="mage-fire" else 96)
                and base==r["humanoid"] and base["damage"]>0
                and r["murloc"]==dict(base,damage=4*base["damage"]), "Incorrect family multiplier")
    ui, = read(root/"ui","forever-murloc-eye-dev")
    job = read(root/"after",str(EYE))
    require(all(ui[k]==job[k] for k in ("native","bestDps","revision","scored","foreignGuestHTTP"))
            and len(ui["rows"])==4 and {(r["lang"],r["width"]) for r in ui["rows"]}==
            set(product(("ru","en"),(390,1440))), "Wrong browser result")
    for row in ui["rows"]:
        shot = root/"ui"/f'forever-murloc-eye-murloc-{row["lang"]}-{row["width"]}.png'
        require(not row["errors"] and not row["overflow"] and not row.get("clipped") and "Δ" in row["line"]
                and shot.read_bytes().startswith(b"\x89PNG") and shot.stat().st_size>5000, "Broken capture")
    coverage(root,domain,write,items=923,placements=2471,previous=PREVIOUS)
