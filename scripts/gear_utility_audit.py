"""Reconcile WoWSims clones, independent stat probes and the DEV comparison results."""
import argparse
from collections import defaultdict
import csv
from pathlib import Path

from gear_regen_audit import key, pinned, read, require

OLD = "1324f5f260022ca40185e0b29c2f1c8a6ed0e8ee"
NEW = "a02a3c96a3c40d243e02f93f483105d9a716e123"


def measured(root):
    for name,sha in (
        ("effects","ab76a017d5129841da700f4f824a4e41deebd7764b82ad543c4c41853fd2cebe"),
        ("a","de7eb367b3d6550025d7a546e77db2c5cb4da4fad7577e150f4cfd3f87bfe333"),("b","1a50da7f42b16e6cee800bf413978897fc24e40801579dbc7bef4215f528b2a8"),("native-utility","a6df5462f0d65e5a5033ebca86d00ceb9b1eaeba12d9f69000b982d60d6cce2f"),
        ("placements-a","7f07409137dbd9c26288fbcacb9e313aa1aa17ebd1e6764d7f59c838b985bd72"),("placements-b","392c443378e32f9e93b8ce952fa4a7b8deaeff7cbd2f88725b874852319586b4")):
        pinned(root/(name+".json"),sha)
    table = read(root,"native-utility")
    spells = {}
    for item in read(root,"effects")["items"]:
        if (item["registry"]=="Обработчик не зарегистрирован" and
                item["group"] in ("mechanic-aura","movement-or-stealth") and item["id"]!=14024):
            effect, = item["effects"]
            require(not effect["onUse"] and effect["rows"] and
                    all(row["type"]=="E_APPLY_AURA" for row in effect["rows"]), "Different effect")
            spells[item["id"]] = effect["id"]
    rows, skipped, checks = [],[],[]
    for name in ("a","b"):
        doc = read(root,name)
        require(all(doc[k]==table[k] for k in ("native","reference","catalog","encounter")), "Wrong engine")
        rows.extend(doc["rows"])
        skipped.extend(doc["skipped"])
        checks.extend(read(root,"placements-"+name))
    keys = set(map(key,rows))
    refused = {tuple(r[:3]) for r in skipped}
    require(len(keys)==len(rows)==122 and len(refused)==len(skipped)==30 and not keys&refused
            and {r["id"] for r in rows}==set(spells) and len(spells)==19 and len({r["spec"] for r in rows})==9
            and ("rogue-combat",10837,"main_hand") in refused,"Bad measurement domain")
    require(all(r["samples"]==96 and r["nativeSamples"]==750 and r["primary"]==r["stripped"] and
                r["direct"]==r["probe"] and r["spell"]==spells[r["id"]] for r in rows),"Different control")
    require(table["rows"]==sorted([[*key(r),r["item"],r["trial"],r["row"],r["direct"]] for r in rows]),
            "Runtime table mismatch")
    scope = read(root,"scope")
    require(scope["allowed"]==sorted(map(list,keys)) and scope["denied"]==9*19*17-len(rows)
            and scope["mutations"]==len(rows)*10,"Wrong placement controls")
    require(set(map(key,checks))==keys and len(checks)==len(rows),"Missing comparison")
    domain = defaultdict(list)
    for check in checks:
        spec,ident,slot = key(check)
        result = check["result"]
        require(result["unmodeledUtilitySpell"]==spells[ident] and result["preset"]==spec
                and result["iterations"]==750 and result["duration"]==120 and result["seed"]==3241701
                and result["changes"]=={slot:ident} and result["emptySlots"]==([slot] if check["declined"] else [])
                and abs(result["dps"]-result["baseline"]-result["gain"])<1e-8,"Invalid result")
        suffix = " / пустой слот" if check["declined"] else ""
        domain[ident].append(f'{spec} / {slot} / {check["race"]} / DPS без эффекта {spells[ident]}{suffix}')
    require(sum(bool(r["declined"]) for r in checks)==19,"Different set protections")
    return domain


def coverage(root, domain, write):
    for name,sha in (("forever-coverage","3c013a3904d7d94dddf83a980208a346f853598f7bcca02c27cfb1a6135c89b4"),
                     ("remaining","109e7329e161d9032b0e1e002e3cbcc3285e4f61c22308d9eaecc6c4f2c415e1")):
        old = root/("previous-"+name+".csv")
        pinned(old,sha)
        def records(path):
            return list(csv.reader(path.read_text(encoding="utf-8-sig").splitlines(),delimiter=";"))
        table = records(old)
        if name=="remaining":
            table = [table[0]]+[r for r in table[1:] if int(r[0]) not in domain]
            require(len(table)==187,"Wrong exclusions")
        else:
            for r in table[1:]:
                if checks:=domain.get(int(r[0])):
                    prior = r[4].split(" | ") if r[4] else []
                    require(not set(prior).intersection(checks),"Duplicate placement")
                    r[3:] = [str(len(prior+checks))," | ".join(sorted(prior+checks)),""]
            require(len(table)==929 and sum(int(r[3])>0 for r in table[1:])==742 and
                    sum(int(r[3]) for r in table[1:])==1821,"Different total")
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
    pinned(root/"preview/replay.json","0f4fddb0e511d26f699e5d3176eed0bb799bf23f4cb591e88bf4ae3058cd284e")
    proof = read(root,"preview/replay")
    require(proof==read(root,"after/replay") and len(proof)==7,"Different DEV replay")
    cases = {}
    for r in proof:
        case = r["case"]
        a,b = (read(root,phase+"/"+case) for phase in ("before","after"))
        target = a | {"revision":NEW}
        result = r["native"]
        if result:
            require(a.get("native")=={"unsupported":True} and result["iterations"]==750
                    and result["preset"]==r["spec"] and list(result["changes"].values())==[r["id"]]
                    and result["emptySlots"]==list(result["changes"]), "Unexpected secondary result")
            target["native"] = result
            cases[case] = b
        w = b["bestDps"]
        require(a["revision"]==OLD and b==target and b["domainExhausted"]
                and b["scored"]==2 and b["simulationFights"]==1500 and len(b["slots"])==1,
                "Different DEV result")
        if case in ("head","cloak"):
            require(not w["changes"] and not w["gain"] and "native" not in b
                    and r["gain"]<=1.96*r["error"],"Unconfirmed upgrade")
            continue
        change, = w["changes"]
        require(change["item"]=={"id":r["id"]} and change["oldItem"]=={}
                and [src["npcId"] for src in change["sources"]]==[r["npc"]]
                and w["gain"]>1.96*w["gainStandardError"]>=0 and abs(w["gain"]-r["gain"])<1e-8
                and ("native" in b)==(case!="duration"),"Incorrect swap")
    ui = read(root,"ui/forever-utility-dev")
    require(len(ui)==len(cases)==4,"Incomplete UI scope")
    for case,job in zip(cases,ui,strict=True):
        require(job["foreignGuestHTTP"]==404 and all(job[k]==v for k,v in cases[case].items()),
                "Different browser response")
        require(len(job["rows"])==4 and {(v["lang"],v["width"]) for v in job["rows"]}==
                {(l,w) for l in ("ru","en") for w in (390,1440)},"Missing resolution")
        for v in job["rows"]:
            path = root/"ui"/f'forever-utility-{case}-{v["lang"]}-{v["width"]}.png'
            require(not v["errors"] and not v["overflow"] and not v["clipped"] and
                    "DPS · Δ" in v["line"] and len(v["bosses"])==1 and v["matrix"][0]==["2","2"]
                    and ("своя экипировка" if v["lang"]=="ru" else "own gear") in v["profileCaveat"]
                    and ("эффект новой вещи" if v["lang"]=="ru" else "effect on the new item") in v["utilityNote"]
                    and path.stat().st_size>10000 and path.read_bytes().startswith(b"\x89PNG"),"UI failure")


def audit(root,write=False):
    coverage(root,measured(root),write)
    live(root)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--write",action="store_true")
    args = parser.parse_args()
    audit(args.folder,args.write)
    print("PASS 19 utility items, 122 placements, 7 DEV searches, 16 screenshots")
