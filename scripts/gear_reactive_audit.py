"""Reconcile the reactive armor controls with DEV and historical coverage."""
from collections import defaultdict

from gear_acceptance import SCREENS, confirmed
from gear_regen_audit import pinned, read, require
from gear_terrace_audit import NEW as OLD, ENGINE
from gear_utility_audit import coverage

NEW = "c2e78d9dcd97424443ccc92b050ac49f34a88181"
PREVIOUS = (
    ("forever-coverage","2f88eba23b00508b297963ec62db50606c19f30db8a504d6032986080e0f3a98"),
    ("remaining","2366ee5a96457a06ec3cebbe0c5fa47450c4a848e0536ff16ccb3369623cbafc"),
)
HASHES = {
    "complete":"e6504f4f50f456b86bbffca6de758ffac91d9d92f0049a1126df882f0042e99c",
    "preview":"3c1df1a188346157d3bbb6d7ece6559d01cd339349374d8f9b82870291cfd92f",
    "proof":"f288d7cf17017a9e82c11e0698feb2ab18f352f30d4f25ef16b3a2b16271fce0",
    "baseline":"eea237457a64acd8e96ace68fa9dac52f7889f2bf656843b14f0bf12e70cf5f4",
    "table":"0c7082f76aef851efef88ca5d1b14cb5e1854134cd5fd119f8bac152c59affc8",
    "incoming":"2034e9299be318cd7784ea1262868bd1aed5366e4a6f23314140abe80e56b0b9",
    "events":"afd96a79bdd02a3f420ed440d648de2066d07e634cd55e74e4d228a63ff13a1a",
    "terrace-sources":"b0ffe928a8a5ded6ad363cf548a8aaff3a6ca86654f7378076a407d00fc35576",
}


def additions(root):
    pinned(root/"terrace-sources.json",HASHES["terrace-sources"])
    extra = defaultdict(list)
    for r in read(root,"terrace-sources")["additions"]:
        extra[r["id"]].append(f"The Shaper's Terrace / {r['boss']} ({r['npcId']})")
    return extra


def audit(root,write=False):
    for name,sha in HASHES.items():
        pinned(root/(name+".json"),sha)
    domain = defaultdict(list)
    proof = read(root,"proof")
    events = read(root,"events")
    require(len(proof["rows"])==5 and len(events)==13 and len(read(root,"incoming"))==8,"Different incoming matrix")
    for row,event in zip(proof["rows"],events[:5],strict=True):
        require(row["primary"]==row["stripped"]==event["scores"] and not event["tank"]
                and event["enemyDamage"]==event["blocks"]==event["procs"]==0 and not event["damage"]
                and row["after"]==row["diagnostic"]==row["injected"] and row["nativeSamples"]==row["samples"]==750,
                "Nonzero incoming effect or different native scores")
        domain[row["id"]].append(row["spec"]+" / "+row["slot"]+" / без входящих ударов")
    for row,event in zip(read(root,"incoming"),events[5:],strict=True):
        require(event["tank"] and event["enemyDamage"]>0 and event["scores"]==row["full"]
                and (row["full"]!=row["stripped"])==bool(event["damage"] or event["procs"]),
                "Missing active control")
    preview = read(root,"preview")
    require(preview==read(root,"replay"),"Independent replay differs")
    for key,trial in preview.items():
        a,b = (read(root/phase,key) for phase in ("before","after"))
        case = read(root,"complete")["cases"][key]
        best = max(case["rows"],key=lambda r:r["dps"])
        winner = a["bestDps"]
        change, = winner["changes"]
        require(a["revision"]==OLD and a["engineRevision"]==ENGINE and a["source"]=="loot" and
                a["domainExhausted"] and a["mode"]=="full" and a["scored"]==a["visited"]==int(a["domainSize"])
                ==trial["count"]==1+len(case["rows"]) and a["simulationFights"]==750*a["scored"]
                and confirmed(winner,a["baselineDps"],0) and change["item"]=={"id":best["id"]}
                and sorted(s["npcId"] for s in change["sources"])==best["npcs"]
                and abs(winner["dps"]-best["dps"])<1e-8 and abs(winner["gain"]-best["dpsPerUnit"])<1e-8
                and abs(winner["gainStandardError"]-best["standardError"])<1e-8,"Different winner")
        native = trial["native"]
        blank = read(root,"baseline")[key]
        require(native["noIncomingMelee"] and blank["empty"]==blank["blank"] and
                abs(native["gain"]-blank["tests"]["all"]["dpsPerUnit"])<1e-8 and
                abs(native["standardError"]-blank["tests"]["all"]["standardError"])<1e-8,"Different blank control")
        expected = a | dict(revision=NEW)
        if key.startswith("belt"):
            require(a["native"]=={"unsupported":True},"Changed previous belt")
            expected["native"] = native
        require(b==expected,"Release changed primary ranking or unrelated native score")
    tank = read(root,"tank-before")
    require(tank["revision"]==OLD and tank["native"]=={"unsupported":True}
            and tank["bestDps"]["changes"][0]["item"]=={"id":276742}
            and tank["baselineDps"]!=read(root/"before","belt")["baselineDps"]
            and read(root,"tank-after")==tank | dict(revision=NEW),"Tank comparison leaked")
    ui = read(root/"ui","forever-reactive-dev")
    job = read(root/"after","belt")
    require(ui["revision"]==NEW and ui["engine"]==ENGINE and ui["native"]==job["native"]
            and ui["winner"]==job["bestDps"] and ui["baseline"]==job["baselineDps"]
            and len(ui["rows"])==4 and {(r["lang"],r["width"]) for r in ui["rows"]}==SCREENS,"Incomplete views")
    for row in ui["rows"]:
        message = "блокирования не срабатывают" if row["lang"]=="ru" else "blocks are inactive"
        shot = root/"ui"/f'forever-reactive-{row["lang"]}-{row["width"]}.png'
        require(message in row["text"] and not row["overflow"] and not row["errors"]
                and shot.read_bytes().startswith(b"\x89PNG") and shot.stat().st_size>10000,"Missing localized caveat")
    coverage(root,domain,write,items=805,placements=2077,previous=PREVIOUS,additions=additions(root))
