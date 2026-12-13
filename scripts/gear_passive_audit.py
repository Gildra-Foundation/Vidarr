"""Audit slot 17 controls, API responses and browser reports without network access."""
import argparse
import csv
from collections import defaultdict
from pathlib import Path

from gear_regen_audit import pinned, read, require


def measured(root):
    for name,sha in (
        ("caster.json","bad52fbbf79855d250a76adc1823a166ded6f4159dbb5158fd66ebab3407bd0c"),
        ("other.json","1d6286f6b4b8749415551e0dc1dcbbf6ce70272c27c9db2f1d9c1f9ffa8fe64c"),
        ("scope.json","301d35badb390c206269aa728cd66691de924c5c784c8138d459a93da78f165b"),
        ("declined.txt","a3504794965f6c7cc90e63c1920cd90dccec3787ec0f0531f121e5d758d6ff80"),
        ("native-passive-ranged.json","92f423e30f706d5f91a01b695905ec13728f98032480ef052e1dc4159b3d65cd")):
        pinned(root/name,sha)
    a,b = read(root,"caster"),read(root,"other")
    control = b["hunter"]
    require(control["starts"]==750 and control["attempts"]==44530 and
            control["direct"]!=control["reduced"],"Missing active control")
    rows = a["rows"]+b["rows"]
    table = read(root,"native-passive-ranged")
    require(all(g[k]==table[k] for g in (a,b) for k in ("native","reference","catalog")), "Wrong engine")
    require(len(rows)==40 and len({r["spec"] for r in rows})==5 and len({r["id"] for r in rows})==15
            and all(r["starts"]==750 and r["attempts"]==0 and r["direct"]==r["probe"]==r["passive"]
                    for r in rows), "Different slot contributions")
    require(table["rows"]==sorted([[r[k] for k in ("spec","id","item","row","trial","direct")] for r in rows]),
            "Runtime table mismatch")
    scope = read(root,"scope")
    require(len(scope["refused"])==473 and scope["mutations"]==160 and
            sorted(scope["accepted"])==sorted([[r["spec"],r["id"],"ranged",r["row"]] for r in rows]),
            "Unverified placement")
    by_id = defaultdict(list)
    for r in rows:
        by_id[r["id"]].append(f'{r["spec"]} / ranged / {r["race"]} / без дальних атак')
    return by_id


def coverage(root, domain, write):
    for name, sha in (("forever-coverage","fe2715aefc934f10fb7762030c4cc17bc6af1044a0a45403673d3e48513ca7f0"),
                      ("remaining","6dd70a881f1797c5b2fa6e0fbc355dc4d2f58721bbb6c5ed3b726765ed650629")):
        previous = root/("previous-"+name+".csv")
        pinned(previous,sha)
        rows = list(csv.reader(previous.read_text(encoding="utf-8-sig").splitlines(), delimiter=";"))
        if name=="remaining":
            rows = [rows[0]]+[r for r in rows[1:] if int(r[0]) not in domain]
            require(len(rows)==226, "Incorrect remainder")
        else:
            for r in rows[1:]:
                if checks:=domain.get(int(r[0])):
                    require(r[3]=="0" and not r[4],"Repeated placement")
                    r[3:] = [str(len(checks))," | ".join(sorted(checks)),""]
            require(len(rows)==929 and sum(int(r[3])>0 for r in rows[1:])==703 and
                    sum(int(r[3]) for r in rows[1:])==1544, "Incorrect coverage")
        for r in rows[1:]:
            if r[0]=="13534":
                r[2 if name=="remaining" else 5]="Пробивание заклинаниями"
        dest = root/(name+".csv")
        if write:
            with dest.open("w",encoding="utf-8-sig",newline="") as stream:
                csv.writer(stream,delimiter=";").writerows(rows)
        require(list(csv.reader(dest.read_text(encoding="utf-8-sig").splitlines(),delimiter=";"))==rows,
                "Altered coverage")


def replays(root):
    data = read(root,"full")
    table = read(root,"native-passive-ranged")
    require([[r["spec"],r["id"]] for r in data]==[r[:2] for r in table["rows"]],"Missing native replay")
    controls = {}
    for entry in data:
        spec,ident,res = entry["spec"],entry["id"],entry["result"]
        require(res["engine"]=="ForeverSims" and res["revision"]==table["native"] and res["preset"]==spec
                and res["duration"]==120 and res["seed"]==3241701 and res["iterations"]==750
                and res["changes"]=={"ranged":ident} and res["emptySlots"]==["ranged"]
                and res["standardError"]>=0 and abs(res["dps"]-res["baseline"]-res["gain"])<1e-8,
                "Unexpected trial")
        controls[spec,ident] = res
    return controls


def live(root, controls):
    pinned(root/"preview/replay.json","28ef9bb83f0e4daf697f9c097de7218f6f34daf95e9fa9f22122a2f8e6479644")
    proof = read(root,"preview/replay")
    require(read(root,"after/replay")==proof,"Different DEV replay")
    previous = "a9a823f7e584ba9d665037b1bbdecaf25a14b65e"
    current = "894c576ec7e4bdf54e1cec6631d7635a6db4fd6f"
    for phase in ("before","after","final"):
        snap = read(root,"smoke-"+phase)
        require(snap["foreverWorker"]==(previous if phase=="before" else current) and
                snap["origin"]=="https://dev.wowarcana.com" and snap["webImage"]=="wowarcana-dev-web:2d04061b6"
                and snap["unverifiedRaidRequest"]==400 and snap["guestSaved"]==0 and
                all(snap[k]=="healthy" for k in ("web","api","forever-market","simulation","postgres","edge")),
                "Incorrect release or smoke")
    for row in proof:
        case = row["case"]
        left,right = [read(root,phase+"/"+case) for phase in ("before","after")]
        require(left["revision"]==previous and right["revision"]==current and right["slots"]==[16]
                and right["domainExhausted"] and right["source"]=="loot" and right["mode"]=="full"
                and abs(right["bestDps"]["gain"]-row["gain"])<1e-8 and row["native"]==right.get("native",{})
                and left | {"revision":current, **({"native":row["native"]} if row["native"] else {})}==right,
                "Altered primary result")
        if case in ("resist","hunter"):
            require(not right["bestDps"]["changes"] and not row["native"] and row["gain"]==0,"False positive")
            continue
        change, = right["bestDps"]["changes"]
        require(left["native"]=={"unsupported":True} and change["slot"]=="Ranged" and not change["oldItem"]
                and change["acquisition"]=="loot" and right["bestDps"]["copper"]==0 and
                row["gain"]>1.96*right["bestDps"]["gainStandardError"], "Incorrect award")
        require(controls.get((row["spec"],change["item"]["id"]),{"unsupported":True})==row["native"],
                "Preset disagrees with primary swap")
    name = "forever-passive-ranged"
    ui = read(root,"ui/"+name+"-dev")
    require(len(ui)==4,"Incomplete browser evidence")
    for job,case in zip(ui,("mage","rogue","warrior","armor"),strict=True):
        expected = read(root,"after/"+case)
        require(job["foreignGuestHTTP"]==404 and all(job[k]==v for k,v in expected.items()),
                "Different browser result")
        views = job["rows"]
        require(len(views)==4 and {(v["lang"],v["width"]) for v in views}==
                {(l,w) for l in ("ru","en") for w in (390,1440)},"Missing screen size")
        for v in views:
            require(not v["errors"] and not v["overflow"] and not v["clipped"] and
                    ("DPS · Δ" in v["line"])==(case!="armor") and len(v["bosses"])==1
                    and v["matrix"][0]==["2","2"] and v["matrix"][2]==["0","0"],
                    "Incorrect browser comparison")
            image = root/"ui"/f'{name}-{case}-{v["lang"]}-{v["width"]}.png'
            require(image.stat().st_size>10000 and image.read_bytes().startswith(b"\x89PNG"),"Missing screenshot")


def piercing(root):
    pinned(root/"piercing-pairs.json","92dcf3f66c84447b6bc891670c65803090fcc6368f65ab65140cab66e53969ca")
    data = read(root,"piercing-pairs")
    pairs = data.pop("paired")
    require(data==read(root,"piercing") and len(data["rows"])==149 and len(pairs)==7 and
            [[r["spec"],r["id"],r["slot"]] for r in pairs]==[r[:3] for r in data["skipped"]],
            "Missing secondary loadout")
    require(len(data["edges"])==9 and all(r["hashes"]["0"]==r["hashes"]["5"]!=r["hashes"]["6"]
            for r in data["edges"]),"Threshold no longer reproduced")
    rows = data["rows"]+pairs
    require(all(r["full"]-r["removed"]==r["amount"]==data["amounts"][str(r["id"])] and
                bool(r["changed"])==(r["direct"]!=r["without"])==(r["full"]>=6) for r in rows) and
            len({r["id"] for r in rows if r["changed"]})==19 and sum(bool(r["changed"]) for r in rows)==63,
            "Incorrect spell piercing response")


def precision(root):
    web = root/"web"
    current = read(web,"smoke-after")
    final = read(web,"smoke-final")
    for snap in (current,final):
        require(snap["webImage"]=="wowarcana-dev-web:f0df28ac9" and
                snap["origin"]=="https://dev.wowarcana.com" and snap["unverifiedRaidRequest"]==400 and
                snap["foreverWorker"]==read(root,"smoke-after")["foreverWorker"] and
                all(snap[k]=="healthy" for k in ("web","api","forever-market","simulation","postgres","edge")),
                "Incorrect web rollout")
    queue = read(web,"queue-f0df28ac9")
    require(len(queue["rows"])==4 and {(r["lang"],r["width"]) for r in queue["rows"]
            if not r["overflow"] and not r["errors"] and r["fullStatus"]==r["duplicateStatus"]==429
            and r["reopenedAndRetried"]}=={(l,w) for l in ("ru","en") for w in (390,1440)},"Queue failed")
    prefix = "forever-passive-ranged"
    first,last = (read(p,"ui/"+prefix+"-dev") for p in (root,web))
    for before,after,case,primary,secondary in zip(first,last,("mage","rogue","warrior","armor"),
            ("0.63","0.0017","0.0035","0.0011"),("0.11","0.0018","0.0031",None),strict=True):
        prior,new = before.pop("rows"),after.pop("rows")
        require(before==after,"UI formatting changed the search")
        for a,b in zip(prior,new,strict=True):
            lang,width = a["lang"],a["width"]
            mark = "," if lang=="ru" else "."
            require(b.pop("primaryError")=="± "+primary.replace(".",mark),"Loss of primary precision")
            if case in ("rogue","warrior"):
                require(a["line"].endswith("± 0"),"Missing previous rounding error")
                a["line"] = a["line"][:-1]+secondary.replace(".",mark)
            require(a==b,"Different browser output")
            screen = web/"ui"/f"{prefix}-{case}-{lang}-{width}.png"
            require(screen.stat().st_size>10000 and screen.read_bytes().startswith(b"\x89PNG"),"Missing new screen")


def audit(root,write=False):
    pinned(root/"full.json","1d4b218c683cd76648e1f81fa662a00fd4920d0b1ad1ab44a8ae67c0a446cf3d")
    require(read(root,"repeat")==read(root,"full"),"Different repeat")
    coverage(root,measured(root),write)
    piercing(root)
    live(root,replays(root))
    precision(root)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("--write",action="store_true")
    args = parser.parse_args()
    audit(args.root,args.write)
    print("PASS 15 drops, 40 placements, 473 exclusions, 160 mutations, 156 piercing pairs, 8 searches, 32 screenshots")
