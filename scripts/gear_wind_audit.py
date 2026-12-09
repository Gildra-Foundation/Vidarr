"""Reconcile Second Wind timing, independent rankings and restored DEV jobs."""
from gear_acceptance import SCREENS, confirmed
from gear_reactive_audit import NEW as OLD, ENGINE
from gear_regen_audit import pinned, read, require
from gear_utility_audit import coverage

NEW = "7ff03ac110b980aca1dcedcce8aaa80899cbaf7d"
PREVIOUS = (
    ("forever-coverage","c9b03c4e1e5d378a2b3b499a16e060d0f80ebec771abb8e8de87e6e3c9c97cf1"),
    ("remaining","aba976fdf8feabc9679526f5f6262c542764b4106fc11a9e655639ab0bf6779c"),
)
HASHES = {
    "complete":"07f39783669fe8f3d154bb6e41b6ac87b4d5cfd8ad49b184599dbecc1049fb8a",
    "preview":"5320a63336cdcf80f7ee2ef5dac2662d28f9337669d2ac1c65a710f090731eb5",
    "primary":"1094c4584ba2cde0f6fc789842aa354df526f1b5f30ec20232c08ec765b6bb76",
    "native":"e0c8bdfa87b261541261867826d4c9ab3e81640f4bfc05be0e416d9e68929241",
    "baseline":"5ec28f9159a232698ffddb5f517c7881182c3c591c07ac73f13d7f02002cb98b",
}


def audit(root,write=False):
    for name,sha in HASHES.items():
        pinned(root/(name+".json"),sha)
    base = read(root,"baseline")
    rows = read(root,"primary")["rows"]
    require(len(base)==9 and all(v["before"]==v["after"] for v in base.values())
            and len(rows)==36 and {(r["spec"],r["slot"],r["area"]) for r in rows}
            =={(s,i,a) for s in base for i in [12,13] for a in [0,2]}, "Missing Second Wind controls")
    for r in rows:
        if r["spec"] in ("rogue-combat","warrior-fury"):
            require(r["changed"]==r["events"]==r["actual"]==r["casts"]==0,"Non-mana trigger")
        else:
            require(0<r["actual"]<=r["gain"]==r["events"]*(126 if r["area"] else 63)
                    and 0<r["events"]<=10*r["casts"]<=7500,"Bad mana total")
    preview = read(root,"preview")
    require(preview==read(root,"replay") and len(preview)==5,"Changed trials")
    placements = []
    for r in read(root,"native")["rows"]:
        spec = r["spec"]
        race = {"druid-balance":"Night Elf","shaman-elemental":"Dwarf"}.get(spec,"Human")
        placements.append(f"{spec} / trinket2 / {race}")
        require(r["after"]==r["diagnostic"]==r["injected"]!=r["stripped"] and
                r["events"]==10*r["casts"]==7500 and 0<r["actual"]<=472500,"Bad tick replay")
        a,b = (read(root/phase,spec) for phase in ("before","after"))
        case = read(root,"complete")["cases"][spec]
        best = max(case["rows"],key=lambda x:x["dps"])
        change, = a["bestDps"]["changes"]
        require(a["revision"]==OLD and a["engineRevision"]==ENGINE and a["slots"]==[13]
                and a["source"]=="loot" and a["locations"]==["blackrock-depths"]
                and a["mode"]=="full" and a["domainExhausted"] and a["scored"]==5
                and a["visited"]==int(a["domainSize"])==6 and a["simulationFights"]==3750
                and confirmed(a["bestDps"],a["baselineDps"],0) and change["oldItem"]=={}
                and best["id"]==11819 and change["item"]=={"id":11819}
                and abs(best["dps"]-a["bestDps"]["dps"])<1e-8
                and a["native"]=={"unsupported":True}
                and b==a | dict(revision=NEW,native=preview[spec]["native"]),"Changed DEV ranking")
    excluded = read(root,"excluded")
    require(set(excluded)=={"first","shared"},"Missing exclusion")
    for key,job in excluded.items():
        require(job["revision"]==NEW and job["engineRevision"]==ENGINE and job["domainExhausted"]
                and job["slots"]==([12] if key=="first" else [13])
                and job["scored"]==(5 if key=="first" else 4)
                and job["bestDps"]["changes"][0]["item"]=={"id":11819}
                and job["native"]=={"unsupported":True},"Unmeasured Second Wind comparison")
    ui = read(root/"ui","forever-wind-dev")
    job = read(root/"after","mage-fire")
    require(ui["revision"]==NEW and ui["engine"]==ENGINE and ui["native"]==job["native"]
            and ui["winner"]==job["bestDps"] and ui["baseline"]==job["baselineDps"]
            and len(ui["rows"])==4 and {(r["lang"],r["width"]) for r in ui["rows"]}==SCREENS,"Incomplete views")
    for r in ui["rows"]:
        shot = root/"ui"/f'forever-wind-{r["lang"]}-{r["width"]}.png'
        require("750" in r["text"] and not r["overflow"] and not r["errors"]
                and shot.read_bytes().startswith(b"\x89PNG") and shot.stat().st_size>10000,"Missing UI evidence")
    coverage(root,{11819:placements},write,items=806,placements=2082,previous=PREVIOUS)
