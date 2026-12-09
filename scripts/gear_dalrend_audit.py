"""Audit DEV slot boundaries, set contribution, both engines and the four localized views."""
import argparse
from itertools import product
from pathlib import Path

from gear_regen_audit import pinned, read, require
from gear_silksand_audit import NEW as OLD
from gear_utility_audit import coverage

NEW = "604d3d6595367fec8f2c4763d1a6faa69c569249"
PREVIOUS = (
    ("forever-coverage","1778ba2c3a4a8d654981e6ea12a46ec1b5ac229b16facb2ae003ee628e191e9f"),
    ("remaining","7466de5f699bbaf8aa46f39d2503f2db026d29d54bffa91dd1f28d218d09b925"),
)
FILES = {
    "bonus":"371a7282d7fdb3aa2a3f171a8381bbaadc1b9681b9270e5fe91eb4f8345889f3",
    "table":"b604a0c569c6cd11dc7ceefece2b67f9ad47e877d7fe9da99a45813a7c353aac",
    "reference":"47d28df2415c34d4fa684fa5625553cacaa60f57e1b2e24154e812a7a34b12bb",
    "preview":"5e76be1a34793c3437738a1c08b88eb704675b0106927677884a7c42a5f6fe11",
}
CASES = {"finish":((5191,12939),[14],6),"main":((5191,5192),[14],6),
         "off":((12940,5192),[15],9),"pair":((5191,5192),[14,15],80)}


def locked(root):
    for mode,second in product(("quick","full"),(True,False)):
        name=mode+("-both" if second else "-main")
        old,now=[read(root,phase+"/"+name) for phase in ("locked-before","locked-after")]
        for job,rev in ((old,OLD),(now,NEW)):
            require(job["revision"]==rev and job["mode"]==mode and job["slots"]==([14,15] if second else [14])
                    and job["source"]=="loot" and job["locations"]==["uldaman"] and job["budgetCopper"]==0
                    and job["baselineDps"]==old["baselineDps"] and job["engineRevision"]==read(root,"bonus")["reference"],
                    "Changed Uldaman scope")
        require([(x["slot"],x["item"],x["oldItem"],x["acquisition"]) for x in old["bestDps"]["changes"]]==[
            ("MainHand",{"id":274432},{"id":5191},"loot"),("OffHand",{},{"id":15964},"remove")]
            and old["bestDps"]["gain"]>0, "Missing original removal")
        if second:
            require(now["bestDps"]==old["bestDps"] and now["scored"]==old["scored"]==5,
                    "Lost selected two-handed upgrade")
        else:
            require(now["scored"]==1 and not now["bestDps"]["changes"] and now["bestDps"]["gain"]==0
                    and now["bestDps"]["dps"]==now["baselineDps"], "Unselected off-hand changed")
        if mode=="full":
            require(now["domainExhausted"] and now["visited"]==int(now["domainSize"])==(8 if second else 4)
                    and now["quickComparison"]["bestDps"]==now["bestDps"], "Incomplete search")
            if not second:
                require(old["visited"]==7 and not old["domainExhausted"], "Missing original overcount")


def audit(root,write=False):
    for name,sha in FILES.items():
        pinned(root/(name+".json"),sha)
    for phase in ("before","after","final"):
        snap=read(root,"smoke-"+phase)
        require(snap["origin"]=="https://dev.wowarcana.com" and snap["webImage"]=="wowarcana-dev-web:a4722d640"
                and snap["foreverWorker"]==(OLD if phase=="before" else NEW) and snap["guestSaved"]==0
                and snap["unverifiedRaidRequest"]==400 and all(snap[k]=="healthy" for k in
                ("web","edge","api","simulation","postgres","forever-market")), "Incorrect DEV release")
    locked(root)
    proof,ref,bonus=read(root,"preview"),read(root,"reference"),read(root,"bonus")
    require(proof==read(root,"replay") and ref["unique"]==80, "Different replay")
    for label,(start,slots,count) in CASES.items():
        old,now=[read(root,p+"/"+label) for p in ("before","after")]
        case=ref["cases"][label]
        rows=case["rows"]
        valid=[r for r in rows if r["dpsPerUnit"]>1.96*r["standardError"]]
        best=max(valid,key=lambda r:r["dps"])
        win=now["bestDps"]
        require(old["revision"]==OLD and now["revision"]==NEW and now["mode"]=="full"
                and now["engineRevision"]==bonus["reference"] and now["slots"]==slots
                and now["locations"]==["blackrock-spire"] and now["source"]=="loot" and now["budgetCopper"]==0
                and now["domainExhausted"] and now["visited"]==int(now["domainSize"])
                and now["scored"]==len(rows)==count and now["simulationFights"]==750*count
                and now["native"]==proof[label]["native"] and old["native"]=={"unsupported":True}
                and abs(now["baselineDps"]-case["base"])<1e-8, "Unexpected domain or preset")
        hands=list(start)
        for swap in win["changes"]:
            idx={"MainHand":14,"OffHand":15}.get(swap["slot"])
            require(idx in slots and swap["oldItem"]=={"id":hands[idx-14]} and swap["acquisition"]=="loot"
                    and all(s["location"]=="blackrock-spire" for s in swap["sources"]), "Different equipped slot")
            hands[idx-14]=swap["item"]["id"]
            if hands[idx-14]==12940:
                require([s["npcId"] for s in swap["sources"]]==[10429],"Wrong source")
        require(win==old["bestDps"] and not win["lots"] and hands==best["hands"] and
                abs(win["gain"]-best["dpsPerUnit"])<1e-8 and abs(win["dps"]-best["dps"])<1e-8
                and abs(win["gainStandardError"]-best["standardError"])<1e-8, "Different best drop")
        effect=now.get("setEffects",{}).get("bestDps")
        if label=="finish":
            control=bonus["rows"]["warrior-fury"]
            require(effect and effect["gained"]==[dict(id=41,count=2,name="Dal'Rend's Arms")]
                    and not effect["lost"] and effect["iterations"]==750
                    and abs(effect["gain"]-control["dpsPerUnit"])<1e-8
                    and abs(effect["gain"]+effect["withoutGain"]-win["gain"])<1e-8, "Wrong set contribution")
        else:
            require(not effect, "Unexpected set threshold")
    job,=read(root,"ui/forever-dalrend-dev")
    finish=read(root,"after/finish")
    require(job["foreignGuestHTTP"]==404 and all(job[k]==v for k,v in finish.items()
            if k not in ("visited","domainSize","quickComparison")), "Different UI result")
    require(len(job["rows"])==4 and {(r["lang"],r["width"]) for r in job["rows"]}==
            set(product(("en","ru"),(390,1440))), "Missing viewport")
    for r in job["rows"]:
        shot=root/"ui"/f'forever-dalrend-finish-{r["lang"]}-{r["width"]}.png'
        require(not r["errors"] and not r["overflow"] and not r["clipped"] and "DPS · Δ" in r["line"]
                and r["profileCaveat"] and r["profileLabel"] and any("Dal'Rend's Arms ×2" in s for s in r["setLines"])
                and r["bosses"]==["Вождь Ренд Чернорук" if r["lang"]=="ru" else "Warchief Rend Blackhand"]
                and shot.read_bytes().startswith(b"\x89PNG") and shot.stat().st_size>10000, "Invalid UI evidence")
    # Count distinct item/preset/slot combinations once even with two different companions.
    domain={12939:[],12940:[]}
    for r in read(root,"table")["rows"]:
        if len(r["changed"])==1 and not r["held"]:
            ident,=r["changed"]
            domain[ident].append(r["spec"]+" / "+("main_hand" if ident==12940 else "off_hand")+" / Дал’Ренд")
    coverage(root,domain,write,items=754,placements=1905,previous=PREVIOUS)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("--write",action="store_true")
    args=parser.parse_args()
    audit(args.root,args.write)
    print("PASS")
