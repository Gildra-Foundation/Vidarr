"""Audit the Forever rogue axe rule, guarded placements and both occupied hand searches."""
from collections import defaultdict
from itertools import product
import json

from gear_rod_audit import NEW as OLD
from gear_regen_audit import pinned, read, require
from gear_utility_audit import coverage

NEW = "8676d3cd0d0c3a8cd088b738c54a1ae5f5db4e35"
PREVIOUS = (
    ("forever-coverage","068aa334da5806cc0cb8683758196ab03622520d190fcb3a1a98c27cb780ece8"),
    ("remaining","854857c9cb5aa6b81dc778c5d985eeadcb26b95ca9c40b42585d2c202a4a1525"),
)
HASHES = {
    "table.json":"720bd9fa3730b153136eed50e0b8cd5c6a9efc13dd61890704e10e1510295918",
    "axes.jsonl":"0877a80cbfe15d669b5f06aa429a078cca250ad8db2e8f31e03315c8d0a526bf",
    "direct.jsonl":"2a6f4d9ed0c22060f188625440bc5f928c2e56dc5de04030d6d083d049cc1ab1",
    "invalid.json":"83edff8ba3b655f239c9990cd0ebe2ab81571b1c9807c845e5972ab48d3c09e0",
    "baseline.json":"5ec28f9159a232698ffddb5f517c7881182c3c591c07ac73f13d7f02002cb98b",
    "additional.jsonl":"dfc96d79363cc6ffcba92deca99ff1a20d3750e6d736a989248c375f85333e78",
}
CASES = {"main":(270256,271095,14,261319,2),"off":(6692,5196,15,4421,3)}


def lines(path):
    return [json.loads(v) for v in path.read_text().splitlines()]


def controls(root):
    for name,sha in HASHES.items():
        pinned(root/name,sha)
    domain = defaultdict(list)
    baseline = read(root,"baseline")
    require(len(baseline)==9 and all(r["before"]==r["after"] for r in baseline.values())
            and len(read(root,"invalid"))==7,"Changed axe guard")
    slots = {14:"main_hand",15:"off_hand"}
    direct = {(r["id"],slots[r["index"]]):r for r in lines(root/"direct.jsonl")}
    preview = read(root,"preview")
    trials = {}
    for name in ("axes","additional"):
        for r in lines(root/(name+".jsonl")):
            spec = r.get("spec","rogue-combat")
            i,slot = r["id"],r["slot"]
            if name=="axes":
                require((i,slot) in direct and "cannot be equipped" in r["prior"] and
                        r["baseline"]==baseline[spec]["before"],"Missing pre-patch rejection")
            else:
                require(r["primary"]==r["stripped"],"Unexpected conditional gain")
            key = f"{spec}-{i}-{slot}"
            native = preview[key]
            require(r["after"]==r["observed"]==r["restored"] and r["starts"]==native["iterations"]==750
                    and (r["attempts"]>0)==(spec in ("rogue-combat","warrior-fury"))
                    and r["dps"]==native["dps"] and native["changes"]=={slot:i} and native["emptySlots"]==[],
                    "Different occupied hand trial "+key)
            trials[spec,i,slot] = (r["trial"],r["after"])
            race = "Dwarf" if spec=="shaman-elemental" else "Human"
            domain[i].append(f"{spec} / {slot} / {race}")
    table = read(root,"table")
    require(len(trials)==len(preview)==len(table["rows"])==18 and len(direct)==9 and
            all(trials[s,i,slot]==(trial,after) for s,i,slot,_,_,trial,after in table["rows"]),"Changed axe map")
    return domain


def audit(root,write=False):
    domain = controls(root)
    preview = read(root,"preview")
    require(preview==read(root,"replay"),"Different replay")
    pages = read(root,"ui/forever-axes-dev")
    require(len(pages)==2,"Missing browser case")
    for key,(item,old,index,boss,count) in CASES.items():
        a,b = (read(root/step,key) for step in ("before","after"))
        scores = read(root/"rank",key)
        best = max(scores,key=lambda r:r["dps"])
        swap, = a["bestDps"]["changes"]
        native = preview[f"rogue-combat-{item}-{key}_hand"]
        require(a["revision"]==OLD and a["native"]=={"unsupported":True}
                and a["foreignGuestHTTP"]==404 and a["domainExhausted"] and a["slots"]==[index]
                and a["visited"]==int(a["domainSize"])==count+1 and a["scored"]==len(scores)==count
                and a["simulationFights"]==750*count and swap["oldItem"]=={"id":old}
                and best["id"]==item==swap["item"]["id"] and [s["npcId"] for s in swap["sources"]]==[boss]
                and abs(best["dpsPerUnit"]-a["bestDps"]["gain"])<1e-8
                and best["dpsPerUnit"]>1.96*best["standardError"] and native["gain"] < -1.96*native["standardError"]
                and b==a|dict(revision=NEW,native=native),"Different occupied hand search "+key)
        web, = [v for v in pages if v["slots"]==[index]]
        require(all(web.get(k)==v for k,v in b.items() if k not in ("domainSize","visited","effectRevision"))
                and len(web["rows"])==4 and {(r["lang"],r["width"]) for r in web["rows"]}
                ==set(product(("ru","en"),(390,1440))),"Missing browser results")
        for r in web["rows"]:
            require(not r["errors"] and not r["clipped"] and not r["overflow"] and "DPS · Δ" in r["line"]
                    and r["summary"] and r["profileCaveat"] and r["primaryError"].startswith("± "),"Bad axe result")
            for suffix in ("","-closed"):
                shot = root/"ui"/f'forever-axes-{key}-{r["lang"]}-{r["width"]}{suffix}.png'
                require(shot.read_bytes().startswith(b"\x89PNG") and shot.stat().st_size>10000,"Missing axe screenshot")
    coverage(root,domain,write,items=855,placements=2267,previous=PREVIOUS)
