"""Reconcile Highlander thresholds, HP5 trials and real DEV searches offline."""
import argparse
import csv
from collections import defaultdict
from pathlib import Path

from gear_regen_audit import key, pinned, read, require

OLD = "3093776f26362b3c4070acb68b0adb6a781af419"
NEW = "1324f5f260022ca40185e0b29c2f1c8a6ed0e8ee"
PLATE = {"warrior-fury":467, "paladin-retribution":468}
SHOULDERS = {(spec, i, "shoulders") for spec in PLATE for i in (6461,7684,9476)}


def measures(root):
    for name, sha in (
        ("a", "162e0676068b7a15481c9ef2c8b393974e6c2cb0f8229329275056a21f75abe6"),
        ("b", "4a639bd193e4d1d926008b9049bb065875dee5d437ae21cedbf26f28f46665ab"),
        ("sets-new", "b921b10c56a20bfd4b80d4f5aa563548a16bcd3d2ea78df632f6e374746f2d96"),
        ("placements", "6de970aea1520bcd4187b7990b29b03c6dba0a0d04e5f233edebaedab1ade612"),
        ("empty-sets", "1243187b794876b3a342500e8b7a964498d3cde8df8902d0bca0ded9ebe1f577"),
        ("native-regen", "3abfd05f4c08d9da0df7863a957e893c279a34aa9e508f58a431dc386585dcba")):
        pinned(root/(name+".json"),sha)
    threshold = read(root,"sets-new")
    require(len(threshold)==8 and len({(r["spec"],r["belt"],r["feet"]) for r in threshold})==8,
            "Incomplete set checks")
    for row in threshold:
        n = 1 + row["belt"] + row["feet"]
        lost = [(PLATE[row["spec"]],n)] if n>1 else []
        require([(v["id"],v["count"]) for v in row["lost"]]==lost and row["nativeAllowed"]==(n==1)
                and (row["dps"]>row["disabledDps"])==(n==3),"Wrong threshold or protection")
    table = read(root,"native-regen")
    rows = [r for group in ("a","b") for r in read(root,group)["rows"]]
    require(len(rows)==len(set(map(key,rows)))==119 and all(r["starts"]==750 and r["direct"]==r["probe"]
            and r["reference"]["starts"]==32 for r in rows),"Different health measurements")
    accepted = {key(r):r for r in rows if not r["losses"]}
    require(len(accepted)==109 and SHOULDERS<=accepted.keys() and
            sorted([[k[0],k[1],k[2],r["item"],r["trial"],r["row"],r["direct"]]
                    for k,r in accepted.items()])==table["rows"],"Wrong conversion table")
    rejected = set()
    additions = defaultdict(list)
    for name in ("placements","empty-sets"):
        trials = read(root,name)
        empty = name=="empty-sets"
        require(len(trials)==len(set(map(key,trials))) and set(map(key,trials))==
                (rejected if empty else set(accepted)), "Missing placement")
        for r in trials:
            spec, ident, slot = k = key(r)
            res = r["result"]
            if "declined" in res:
                require(not empty and res["declined"] in ("Set bonus cannot be excluded",
                        "Unverified set definition or equipment"), "Unexpected refusal")
                rejected.add(k)
                continue
            require(res["preset"]==spec and res["changes"]=={slot:ident}
                    and res["unmodeledHealthPer5"]==accepted[k]["hp5"] and res["iterations"]==750
                    and res["duration"]==120 and res["seed"]==3241701 and res["standardError"]>=0
                    and abs(res["dps"]-res["baseline"]-res["gain"])<1e-8
                    and res["emptySlots"]==([slot] if empty else []), "Invalid projection")
            if k in SHOULDERS:
                require(empty==(spec=="paladin-retribution"), "Wrong active set")
                note = " / пустой слот" if empty else ""
                additions[ident].append(f'{spec} / {slot} / {r["race"]} / DPS без регенерации{note}')
    require(len(rejected)==20 and len(additions)==3 and all(len(v)==2 for v in additions.values()),"Bad scope")
    return additions


def coverage(root, domain, write):
    for name,sha in (("forever-coverage","537555befe2497fa309b7a70c7c07e7073635b8478a10aef228bbcef8127f072"),
                     ("remaining","cca09d0642fb72ed59df784a40251c3064e9a4bac615534927c716b27b3faf13")):
        old = root/("previous-"+name+".csv")
        pinned(old,sha)
        def records(path):
            return list(csv.reader(path.read_text(encoding="utf-8-sig").splitlines(),delimiter=";"))
        table = records(old)
        if name=="remaining":
            table = [table[0]]+[r for r in table[1:] if int(r[0]) not in domain]
            require(len(table)==206,"Wrong exclusions")
        else:
            for r in table[1:]:
                if checks:=domain.get(int(r[0])):
                    prior = r[4].split(" | ") if r[4] else []
                    require(not set(prior).intersection(checks),"Duplicate placement")
                    r[3:] = [str(len(prior+checks))," | ".join(sorted(prior+checks)),""]
            require(len(table)==929 and sum(int(r[3])>0 for r in table[1:])==723 and
                    sum(int(r[3]) for r in table[1:])==1699,"Different total")
        path = root/(name+".csv")
        if write:
            with path.open("w",encoding="utf-8-sig",newline="") as stream:
                csv.writer(stream,delimiter=";").writerows(table)
        require(records(path)==table,"Altered report")


def live(root):
    for phase in ("before","after","final"):
        snap = read(root,"smoke-"+phase)
        require(snap["foreverWorker"]==(OLD if phase=="before" else NEW) and
                snap["origin"]=="https://dev.wowarcana.com" and snap["webImage"]=="wowarcana-dev-web:f0df28ac9"
                and snap["unverifiedRaidRequest"]==400 and snap["guestSaved"]==0 and
                all(snap[k]=="healthy" for k in ("web","api","forever-market","simulation","postgres","edge")),
                "Incorrect release or smoke")
    pinned(root/"preview/replay.json","dd8c5dff54cd1a1bb1f5a2fecb06d65b600f976348052e120d6306433d4049dc")
    proof = read(root,"preview/replay")
    require(proof==read(root,"after/replay") and len(proof)==6,"Different DEV replay")
    cases = {}
    for r in proof:
        case = r["case"]
        a,b = (read(root,phase+"/"+case) for phase in ("before","after"))
        target = a | {"revision":NEW}
        result = r["native"]
        if case.endswith("-worn"):
            require(a["native"]=={"unsupported":True} and result["gain"]<0, "Wrong prior preset")
            target["native"] = result
        w = b["bestDps"]
        require(a["revision"]==OLD and b==target and b["domainExhausted"]
                and b["scored"]==b["visited"]==5 and b["simulationFights"]==3750 and b["slots"]==[2]
                and abs(w["gain"]-r["gain"])<1e-8 and abs(w["dps"]-max(r["dps"].values()))<1e-8
                and abs(b["baselineDps"]-r["dps"]["0"])<1e-8, "Different primary response")
        if case.endswith("-set"):
            require(not w["changes"] and not w["gain"] and "native" not in b, "Lost set recommended")
            continue
        change, = w["changes"]
        require(result==b["native"] and result["changes"]=={"shoulders":r["best"]}
                and change["item"]=={"id":r["best"]} and change["slot"]=="Shoulder"
                and change["oldItem"]==({"id":5254} if case.endswith("-worn") else {})
                and [src["npcId"] for src in change["sources"]]==[7272]
                and w["gain"]>1.96*w["gainStandardError"]>=0,"Incorrect swap")
        cases[case] = b
    ui = read(root,"ui/forever-highland-dev")
    for case,job in zip(cases,ui,strict=True):
        require(job["foreignGuestHTTP"]==404 and all(job[k]==v for k,v in cases[case].items()
                if k not in ("domainSize","visited")), "Different browser response")
        require(len(job["rows"])==4 and {(v["lang"],v["width"]) for v in job["rows"]}==
                {(l,w) for l in ("ru","en") for w in (390,1440)},"Missing resolution")
        for v in job["rows"]:
            path = root/"ui"/f'forever-highland-{case}-{v["lang"]}-{v["width"]}.png'
            require(not v["errors"] and not v["overflow"] and not v["clipped"] and
                    "DPS · Δ" in v["line"] and len(v["bosses"])==1 and v["matrix"][0]==["5","5"]
                    and ("своя экипировка" if v["lang"]=="ru" else "own gear") in v["profileCaveat"]
                    and path.stat().st_size>10000 and path.read_bytes().startswith(b"\x89PNG"),"UI failure")


def audit(root,write=False):
    coverage(root,measures(root),write)
    pinned(root/"effects.json","ab76a017d5129841da700f4f824a4e41deebd7764b82ad543c4c41853fd2cebe")
    items = read(root,"effects")["items"]
    with (root/"remaining.csv").open(encoding="utf-8-sig") as file:
        pending = list(csv.reader(file,delimiter=";"))[1:]
    require([(r["id"],r["name"],r["registry"]) for r in items]==
            [(int(r[0]),r[1],r[3]) for r in pending],"Different effect backlog")
    live(root)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--write",action="store_true")
    args = parser.parse_args()
    audit(args.folder,args.write)
    print("PASS 8 thresholds, 109 HP5 placements, 6 DEV searches, 16 screenshots")
