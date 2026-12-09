"""Reconcile measured Flame Lash rolls, family multiplier, DEV rankings and prior class checks."""
from itertools import product
from math import isclose, sqrt

from gear_active_audit import NEW as OLD
from gear_regen_audit import read, require
from gear_utility_audit import coverage

NEW = "35ad348a88fe850a0646236bd17b9baa7b007b13"
PREVIOUS = (
    ("forever-coverage","01753ff321be58391677cfc23e9c47b649578e65ca2e001ba21f68dabfc34ada"),
    ("remaining","61ce4c1e5849365b9e4b917632eb15544270835219cf7ee9a31c78ed6dca390f"),
)


def controls(root):
    baseline = read(root,"baseline-final")
    require(len(baseline)==9 and all(r["before"]==r["after"] for r in baseline.values()),
            "Changed baseline")
    for name in ("primary","events","preview"):
        require(read(root/"checked",name)==read(root/"replay",name),"Changed Flame Lash calculation")
    normal,orc = read(root/"checked","primary")
    require(normal["family"] is None and orc["family"]==10 and normal["clone"]==orc["clone"]
            and normal["clone"]!=normal["after"] and all(normal["control"][k]==orc["control"][k]>0
                for k in ("hits","crits","misses")) and isclose(normal["control"]["damage"]["27655"]*3,
                orc["control"]["damage"]["27655"]),"Incorrect orc multiplier")
    rows = read(root/"checked","events")
    require([r["slot"] for r in rows]==["trinket2","trinket1"] and
            rows[0]["score"]=="6b04b349c1c4fee8661aebd867522ca51460c3036a9c078ea4ef6aae6fc4de26",
            "Changed reference profile")
    for row in rows:
        events = row["events"]
        summary = row["summary"]
        require(row["gear"][row["slot"]]==22321 and len(events)==750 and all(e[0] for e in events)
                and all(summary[k]==sum(e[1][k] for e in events if e[1])
                        for k in ("casts","crits","hits","misses","damage")),"Wrong native events")
        expected = sum(e[0]["damage"] for e in events)
        variance = sum(e[0]["threat"] for e in events)
        count = summary["casts"]
        raw = sum(e[0]["hits"] for e in events)/count
        raw_variance = sum(e[0]["crits"] for e in events)/count-raw**2
        require(summary["expected"]==expected and summary["variance"]==variance and
                0<summary["crits"]<summary["hits"] and count==summary["hits"]+summary["misses"] and
                abs(count-expected)<5*sqrt(variance) and abs(raw-140)<1 and abs(raw_variance-28**2/3)<15
                and summary["meanRaw"]==raw and summary["varianceRaw"]==raw_variance,"Flame Lash distribution")
    return normal


def audit(root,write=False):
    normal = controls(root)
    for spec in ("rogue-combat","warrior-fury"):
        key = spec+"-13164"
        old = read(root.parent/"forever-active-dev/after",key)
        require(old["revision"]==OLD and old["foreignGuestHTTP"]==404 and old["domainExhausted"],
                "Unexpected earlier ranking")
        expected = old|dict(revision=NEW)
        if spec=="rogue-combat":
            native = read(root/"checked","preview")
            require(native["changes"]=={"trinket2":22321} and native["emptySlots"]==["trinket2"]
                    and native["gain"]>1.96*native["standardError"] and old["native"]=={"unsupported":True}
                    and isclose(normal["gain"],old["bestDps"]["gain"]),"Unexpected Flame Lash winner")
            expected["native"] = native
        require(read(root/"after",key)==expected,"Different DEV ranking")
    nine = read(root,"cross/forever-nine-dev")
    previous = read(root.parent/"forever-pair-dev/classes","forever-nine-dev")
    require(nine==[r|dict(revision=NEW) for r in previous] and sum(r["simulationFights"] for r in nine)==20250,
            "Changed class results")
    mixed = read(root,"cross/forever-mixed-dev")
    require(len(nine)==len({r["spec"].split("-")[0] for r in nine})==9 and
            all(r["revision"]==NEW and r["foreignGuestHTTP"]==404 and r["bestDps"]["changes"]
                for r in [*nine,mixed]) and all(r["domainExhausted"] for r in nine)
            and {r["acquisition"] for r in mixed["bestValue"]["changes"]}=={"loot","market"}
            and mixed["bestValue"]["copper"]>0,"Different mixed search or class checks")
    web, = read(root,"ui/forever-lash-dev")
    job = read(root,"after/rogue-combat-13164")
    require(all(web.get(k)==v for k,v in job.items() if k not in ("domainSize","visited","effectRevision"))
            and len(web["rows"])==4 and {(r["lang"],r["width"]) for r in web["rows"]}
            ==set(product(("ru","en"),(390,1440))),"Missing browser results")
    for r in web["rows"]:
        shot = root/"ui"/f'forever-lash-heart-{r["lang"]}-{r["width"]}.png'
        require(not r["errors"] and not r["clipped"] and not r["overflow"] and "DPS · Δ" in r["line"]
                and r["bosses"]==["Властитель Змейталак" if r["lang"]=="ru" else "Overlord Wyrmthalak"]
                and shot.read_bytes().startswith(b"\x89PNG") and shot.stat().st_size>10000,
                "Bad Flame Lash screenshot")
    coverage(root,{22321:["rogue-combat / trinket2 / Human"]},write,items=866,placements=2330,previous=PREVIOUS)
