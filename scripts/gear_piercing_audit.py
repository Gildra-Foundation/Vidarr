"""Reconcile both simulator builds, all piercing trials and the eight DEV comparisons offline."""
import argparse
from collections import defaultdict
import csv
from pathlib import Path

from gear_regen_audit import key, pinned, read, require


def measured(root):
    for file,sha in (
        ("grid.txt","14fcaebb0b5542f6d4660dd7b79418616a0b6a5efed04443ff42da6d3f430ef6"),
        ("stable.json","305c8a110caf484eabaf4753c9b2356bd3ba8e7e3d38da1250fad9ffd1f09a88"),
        ("casters.json","06e4f60ce24d0ca285440bf87c16a39e70785cb8eb2fa72eb3230a3dd12c1c22"),
        ("other.json","cfd56b044ce58052b02423f1c2ff69e070a3ca7748f0b38af9056214dea97487"),
        ("paladin.json","dfb657d356e2959b9d6d68de61bd5556432dd82cf692502e81e2a032d6c37ece")):
        pinned(root/file,sha)
    table = read(root,"native-piercing")
    rows = []
    for group in ("casters","other","paladin"):
        doc = read(root,group)
        require(all(doc[k]==table[k] for k in ("native","reference","catalog")),"Wrong build")
        rows.extend(doc["rows"])
    controls = {key(r) for r in rows}
    require(len(controls)==len(rows)==149 and len({r["spec"] for r in rows})==9
            and len({r["id"] for r in rows})==19 and all(r["result"]==r["probe"] for r in rows)
            and table["rows"]==sorted([[*key(r),r["item"],r["trial"],r["row"],r["result"]] for r in rows]),
            "Different measurements or runtime table")
    active = [r for r in rows if r["points"]>=6]
    require(len(active)==8 and all(r["spec"]=="mage-fire" and min(r["counts"]["rolls"])>0
            and r["counts"]["skipped"]>0 and 0<r["changed"]<=750 and r["delta"]>0 for r in active),
            "Wrong active projections")
    require(all((r["full"]==r["minus"] if r["spec"]=="paladin-retribution" else
            r["changed"]==r["delta"]==sum(r["counts"]["rolls"])==0) for r in rows if r["points"]<6),
            "Incorrect below-threshold trials")
    scope = read(root,"scope")
    require(len(scope["allowed"])==149 and set(map(tuple,scope["allowed"]))==controls
            and scope["excluded"]==2758 and scope["mutations"]==745 and scope["targets"]==45
            and len(set(map(tuple,scope["conflicts"]))-controls)==7,"Incomplete scope")
    return rows


def coverage(root,rows,write):
    domain = defaultdict(list)
    for r in rows:
        mode = "ниже порога" if r["points"]<6 else "дополнительный урон"
        domain[r["id"]].append(f'{r["spec"]} / {r["slot"]} / пробивание {r["points"]} / {mode}')
    for name,sha in (("forever-coverage","77fb90dcb2238b716286aece8e32dbe51f14f3f52f98ded9c3912ccc8e21c931"),
                     ("remaining","9bc5997f41579e5e8819e653e908deb24bffc82ac959e830a71e45330b1d47a7")):
        old = root/("previous-"+name+".csv")
        pinned(old,sha)
        def records(path):
            return list(csv.reader(path.read_text(encoding="utf-8-sig").splitlines(),delimiter=";"))
        table = records(old)
        if name=="remaining":
            table = [table[0]]+[r for r in table[1:] if int(r[0]) not in domain]
            require(len(table)==207,"Wrong exclusions")
        else:
            for r in table[1:]:
                if checks:=domain.get(int(r[0])):
                    require(r[3]=="0" and not r[4],"Repeated item")
                    r[3:] = [str(len(checks))," | ".join(sorted(checks)),""]
            require(len(table)==929 and sum(int(r[3])>0 for r in table[1:])==722 and
                    sum(int(r[3]) for r in table[1:])==1693,"Different total")
        path = root/(name+".csv")
        if write:
            with path.open("w",encoding="utf-8-sig",newline="") as stream:
                csv.writer(stream,delimiter=";").writerows(table)
        require(records(path)==table,"Altered report")


def live(root,rows):
    old = "894c576ec7e4bdf54e1cec6631d7635a6db4fd6f"
    current = "3093776f26362b3c4070acb68b0adb6a781af419"
    for phase in ("before","after","final"):
        snap = read(root,"smoke-"+phase)
        require(snap["foreverWorker"]==(old if phase=="before" else current) and
                snap["origin"]=="https://dev.wowarcana.com" and snap["webImage"]=="wowarcana-dev-web:f0df28ac9"
                and snap["unverifiedRaidRequest"]==400 and snap["guestSaved"]==0 and
                all(snap[k]=="healthy" for k in ("web","api","forever-market","simulation","postgres","edge")),
                "Incorrect release or smoke")
    pinned(root/"preview/replay.json","b001b8ea91f9706e28569901b324712f5bbc0d9143e46cd52c2382be144e788d")
    proof = read(root,"preview/replay")
    require(proof==read(root,"after/replay") and len(proof)==8,"Different DEV replay")
    cases = {}
    controls = {key(r) for r in rows}
    for r in proof:
        case = r["case"]
        a,b = (read(root,phase+"/"+case) for phase in ("before","after"))
        result = r["native"]
        require(a["revision"]==old and b["revision"]==current and a["native"]=={"unsupported":True}
                and a | {"revision":current,"native":result}==b and b["domainExhausted"]
                and b["scored"]==2 and b["simulationFights"]==1500 and len(b["slots"])==1
                and b["bestDps"]["gain"]>1.96*b["bestDps"]["gainStandardError"]>=0 and
                abs(b["bestDps"]["gain"]-r["gain"])<1e-8,"Different primary response")
        slot, = result["changes"]
        change, = b["bestDps"]["changes"]
        require((r["spec"],change["item"]["id"],slot) in controls and result["emptySlots"]==[slot]
                and result["changes"][slot]==change["item"]["id"] and result["iterations"]==750
                and result["preset"]==r["spec"] and result["duration"]==120 and result["seed"]==3241701,
                "Unverified native example")
        cases[case] = b
    ui = read(root,"ui/forever-piercing-dev")
    for case,job in zip(("ring","robe","below","shadow"),ui,strict=True):
        require(job["foreignGuestHTTP"]==404 and all(job[k]==v for k,v in cases[case].items()),
                "Different browser response")
        require(len(job["rows"])==4 and {(v["lang"],v["width"]) for v in job["rows"]}==
                {(l,w) for l in ("ru","en") for w in (390,1440)},"Missing resolution")
        for v in job["rows"]:
            path = root/"ui"/f'forever-piercing-{case}-{v["lang"]}-{v["width"]}.png'
            require(not v["errors"] and not v["overflow"] and not v["clipped"] and
                    "DPS · Δ" in v["line"] and len(v["bosses"])==1 and v["matrix"][0]==["2","2"]
                    and path.stat().st_size>10000 and path.read_bytes().startswith(b"\x89PNG"),"UI failure")


def audit(root,write=False):
    rows = measured(root)
    coverage(root,rows,write)
    live(root,rows)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--write",action="store_true")
    args = parser.parse_args()
    audit(args.folder,args.write)
    print("PASS 149 placements, 19 items, 9 classes, 8 DEV searches, 16 screenshots")
