"""Reconcile raw health counters, guarded swaps and UI evidence without network access."""
import argparse
import csv
from collections import defaultdict
import hashlib
import json
from pathlib import Path


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def read(root, name):
    return json.loads((root/(name+".json")).read_bytes())


def pinned(path, sha):
    require(hashlib.sha256(path.read_bytes()).hexdigest() == sha, "Changed evidence: "+path.name)


def key(r):
    return r["spec"], r["id"], r["slot"]


def measures(root):
    pinned(root/"a.json", "275736644d287cf6bc8c57f8618b39dd522621d0ccff6c44f642bed5a01ebafb")
    pinned(root/"b.json", "efe300d6d1f974a293b30e0e61e5f792185c8f6c0fcd544d95266b77ac6943dc")
    pinned(root/"native-regen.json", "508a2d04e42f7054a7bb2631c5951fef6d776c5b844f2b9650ae35ae1c08e1af")
    table = read(root, "native-regen")
    rows, skipped = [], []
    for group in ("a", "b"):
        data = read(root, group)
        require(all(data[k] == table[k] for k in ("native","reference","catalog")), "Wrong engine")
        rows.extend(data["rows"])
        skipped.extend(data["skipped"])
    require(len(rows) == len(set(map(key,rows))) == 113 and len(skipped) == 45, "Bad population")
    require(all(r["starts"]==750 and r["reference"]["starts"]==32 and r["direct"]==r["probe"]
                for r in rows), "Different samples")
    require(len({r["spec"] for r in rows if r["reference"]["losses"]}) == 7 and
            {r["spec"] for r in rows if r["losses"]} == {"warlock-destruction"}, "Wrong health accounting")
    ok = [r for r in rows if not r["losses"]]
    require(sorted([[*key(r), r["item"], r["trial"], r["row"], r["direct"]] for r in ok]) == table["rows"],
            "Unexpected runtime conversion")
    return {key(r): r["hp5"] for r in ok}


def placements(root, expected):
    by_id = defaultdict(list)
    rejected = set()
    for name in ("placements","empty-sets"):
        rows = read(root, name)
        require(len(rows)==len(set(map(key,rows))) and set(map(key,rows)) ==
                (set(expected) if name=="placements" else rejected), "Missing or duplicate placement")
        for r in rows:
            spec, ident, slot = key(r)
            res = r["result"]
            if "declined" in res:
                require(name=="placements" and res["declined"] in ("Set bonus cannot be excluded",
                        "Unverified set definition or equipment"), "Unexpected refusal")
                rejected.add(key(r))
                continue
            require(res["preset"]==spec and res["changes"]=={slot:ident}
                    and res["unmodeledHealthPer5"]==expected[key(r)] and res["iterations"]==750
                    and res["duration"]==120 and res["seed"]==3241701 and res["standardError"]>=0
                    and abs(res["dps"]-res["baseline"]-res["gain"])<1e-8
                    and res["emptySlots"]==([slot] if name=="empty-sets" else []), "Invalid projection")
            note = " / пустой слот" if name=="empty-sets" else ""
            by_id[ident].append(f'{spec} / {slot} / {r["race"]} / DPS без регенерации{note}')
    require(len(rejected)==17 and len(by_id)==17 and sum(map(len,by_id.values()))==103, "Bad scope")
    return by_id


def coverage(root, controls, write):
    for name, sha in (("forever-coverage","000a19fce216a181c109113646e7e88da5a09995abd94c1f83d73bd723b965cc"),
                      ("remaining","5b3d7f521fa8ac69acb253e6493685b7963dadae7626e9b63b16406ed3c1163a")):
        old = root/("previous-"+name+".csv")
        pinned(old, sha)
        rows = list(csv.reader(old.read_text(encoding="utf-8-sig").splitlines(), delimiter=";"))
        if name=="remaining":
            rows = [rows[0]] + [r for r in rows[1:] if int(r[0]) not in controls]
            for r in rows[1:]:
                if r[0]=="9476":
                    r[2] = "Нельзя подтвердить потерю бонуса исходных наплечников на обоих профилях"
                elif r[0]=="18353":
                    r[2] = "Нет подтверждённого пересчёта дополнительной брони для этой замены"
            require(len(rows)==241, "Wrong outstanding total")
        else:
            for r in rows[1:]:
                if checks:=controls.get(int(r[0])):
                    require(r[3]=="0" and not r[4], "Double counted control")
                    r[3:] = [str(len(checks)), " | ".join(sorted(checks)), ""]
                elif r[0] in ("9476","18353"):
                    r[5] = ("Бонус исходных наплечников" if r[0]=="9476" else "Дополнительная броня")
            require(len(rows)==929 and sum(int(r[3])>0 for r in rows[1:])==688, "Wrong coverage")
        dest = root/(name+".csv")
        if write:
            with dest.open("w", encoding="utf-8-sig", newline="") as stream:
                csv.writer(stream, delimiter=";").writerows(rows)
        require(list(csv.reader(dest.read_text(encoding="utf-8-sig").splitlines(), delimiter=";"))==rows,
                "Incorrect coverage export")


def live(root):
    pinned(root/"preview/replay.json","000c05d8065201173845d70c30675211bd1c8a8b38e76df8571d10741565d76f")
    proof = read(root, "preview/replay")
    require(proof == read(root,"after/replay"), "Replay mismatch")
    old, new = (read(root, "smoke-"+phase) for phase in ("before","after"))
    require(old["foreverWorker"] != new["foreverWorker"] and new["webImage"]=="wowarcana-dev-web:2d04061b6",
            "Wrong release")
    for snapshot in (old,new,read(root,"smoke-final")):
        require(snapshot["foreverWorker"]==(old if snapshot is old else new)["foreverWorker"]
                and snapshot["webImage"]==(old if snapshot is old else new)["webImage"], "Release drift")
        require(snapshot["origin"]=="https://dev.wowarcana.com" and snapshot["unverifiedRaidRequest"]==400
                and all(snapshot[k]=="healthy" for k in ("web","simulation","forever-market","api","postgres","edge")),
                "DEV smoke failed")
    for row in proof:
        case = row["case"]
        left,right = [read(root,phase+"/"+case) for phase in ("before","after")]
        require(left["revision"]==old["foreverWorker"] and right["revision"]==new["foreverWorker"]
                and abs(right["bestDps"]["gain"]-row["gain"])<1e-8 and right.get("native",{})==row["native"]
                and left | {"revision":right["revision"], **({"native":row["native"]} if row["native"] else {})}
                == right, "DEV winner or control changed")
    views = {(lang,width) for lang in ("ru","en") for width in (390,1440)}
    queue = read(root,"queue-2d04061b6")
    require(len(queue["rows"])==4 and {(r["lang"],r["width"]) for r in queue["rows"]
            if not r["overflow"] and not r["errors"] and r["fullStatus"]==r["duplicateStatus"]==429
            and r["reopenedAndRetried"]}==views, "Queue failure")
    scope = dict(new="next",both="both",old="old",life="next",clean=None)
    for phase in ("before","after"):
        ui = read(root,"ui/"+phase)
        require(len(ui["shots"])==20 and [r["name"] for r in ui["runs"]]==list(scope), "Missing UI evidence")
        for run in ui["runs"]:
            name = run["name"]
            require(run["guestHTTP"]==404 and run["data"]["revision"]==
                    (old if phase=="before" else new)["foreverWorker"], "Wrong guest or release")
            if name!="clean":
                job = read(root,phase+"/"+name)
                require(run["data"] | {"engine":"WoWSims Forever"} == job, "API and browser disagree")
            shots = [r for r in ui["shots"] if r["name"]==name]
            require({(s["lang"],s["width"]) for s in shots}==views,"Missing viewport")
            for s in shots:
                expected = scope[name] if phase=="after" else None
                label = ("DPS excludes health regeneration." if s["lang"]=="en" else
                         "Расчёт DPS не учитывает восстановление здоровья.")
                count = min(list(scope).index(name)+1,4) if phase=="after" else 0
                require(s["scope"]==expected and s["text"]==(label if expected else None)
                        and not s["errors"] and not s["overflow"] and s["saved"]==count
                        and s["labels"]==[label]*count, "Incorrect limitation label")
                base = f'{phase}-{name}-{s["lang"]}-{s["width"]}'
                for suffix in (["","-compare"] if name=="clean" else [""]):
                    image = root/"ui"/(base+suffix+".png")
                    require(image.stat().st_size>10000 and image.read_bytes().startswith(b"\x89PNG"), "Invalid image")


def audit(root, write=False):
    pinned(root/"guards.json","b3b766a12556e0871a42faf40f86575b57d15c1eb9772badcb3a5ab7c754979b")
    controls = placements(root, measures(root))
    coverage(root, controls, write)
    live(root)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("--write",action="store_true")
    args = parser.parse_args()
    audit(args.root, args.write)
    print("PASS 113 measurements, 103 placements, 17 set guards, 6 searches, 48 screenshots")
