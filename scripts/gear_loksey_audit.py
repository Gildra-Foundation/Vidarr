"""Reconcile the Scarlet Monastery winner switch across both simulators and the DEV UI."""
import argparse
from itertools import product
from pathlib import Path

from gear_dalrend_audit import NEW as OLD
from gear_regen_audit import pinned, read, require
from gear_utility_audit import coverage

NEW = "ff5a7081bccb5d22a786390defeb00357e97a907"
SPECS = ("rogue-combat", "warrior-fury")
TARGETS = (1, 2, 3, 4, 6, 8)
PREVIOUS = (
    ("forever-coverage","a28b2e8ab678b997c5ff1a65df55f130fc072ccef16b52293e44b49d0019474d"),
    ("remaining","56b99db7c57d12bb0d3e1d1db9163f816879be06354e739817fea82ae6524716"),
)


def native(root):
    pinned(root/"table.json","bbfc1bd60c4300f4d9f10b4dda624b22006e2d4c921c44d8c82cd4acd61f7eff")
    pinned(root/"preview.json","fe5e9c94bb4e33bd1cd371e139a08a31c28aae0e22a59b6dbf02222dbb6916ce")
    table,targets = read(root,"table"),read(root,"targets")
    proof = read(root,"preview")
    require(proof==read(root,"replay") and len(table["rows"])==len(targets)==12,"Incomplete native replay")
    require({(r["spec"],r["target"]) for r in table["rows"]}==set(product(SPECS,TARGETS)),"Changed target domain")
    for row in table["rows"]:
        spec,t = row["spec"],row["target"]
        key = f"{spec}-{t}"
        trial = targets[key]
        require(row["starts"]==750 and row["attempts"]==0 and row["after"]==row["restored"]==row["passive"]
                and row["stats"]==dict(stamina=4,attackPower=13 if t==1 else 4)
                and trial["revision"]==table["native"] and trial["preset"]==spec and trial["targetType"]==t
                and trial["bonusActive"] is (t==1) and trial["iterations"]==750 and trial["duration"]==120
                and trial["seed"]==3241701 and trial["changes"]=={"ranged":274292}
                and trial["emptySlots"]==["ranged"] and abs(trial["gain"]-row["gain"])<1e-8
                and abs(trial["dps"]-trial["baseline"]-trial["gain"])<1e-8
                and trial["gain"]>1.96*trial["standardError"]>0,"Invalid native target measurement")
        if t==1:
            require(trial==proof[key],"Different winning preset")
    return proof


def browser(root,web,job,spec,creature):
    active = creature=="Beast"
    require(web["foreignGuestHTTP"]==404 and web["spec"]==spec and web["creature"]==creature
            and all(web.get(k)==v for k,v in job.items() if k not in ("domainSize","visited")),
            "Different browser result or guest access")
    require(len(web["rows"])==4 and {(r["lang"],r["width"]) for r in web["rows"]}==
            set(product(("en","ru"),(390,1440))), "Missing viewport")
    for r in web["rows"]:
        ru = r["lang"]=="ru"
        boss = (("Псарь Локси" if ru else "Houndmaster Loksey") if active
                else ("Чародей Доан" if ru else "Arcanist Doan"))
        shot = root/"ui"/f'forever-loksey-{spec}-{creature}-{r["lang"]}-{r["width"]}.png'
        require(not r["errors"] and not r["overflow"] and not r["clipped"] and r["bosses"]==[boss]
                and r["primaryError"].startswith("± ") and shot.read_bytes().startswith(b"\x89PNG")
                and shot.stat().st_size>10000, "Invalid UI evidence")
        if active:
            require("DPS · Δ" in r["line"] and r["profileCaveat"] and r["profileLabel"] and
                    r["bonus"]==("Зверь · Бонус предмета действует против этой цели" if ru else
                                 "Beast · Item bonus active against this target") and not r.get("utilityNote"),
                    "Wrong bonus or preset")
        else:
            require("DPS · Δ" not in r["line"] and not r.get("bonus") and not r.get("profileLabel")
                    and r["utilityNote"]==("В расчёте DPS мог не учитываться эффект новой вещи." if ru else
                                           "The DPS calculation may miss an effect on the new item."),
                    "Unverified effect shown as measured")


def audit(root,write=False):
    for phase in ("before","after","final"):
        snap=read(root,"smoke-"+phase)
        require(snap["origin"]=="https://dev.wowarcana.com" and snap["webImage"]=="wowarcana-dev-web:1649518e8"
                and snap["foreverWorker"]==(OLD if phase=="before" else NEW) and snap["guestSaved"]==0
                and snap["unverifiedRaidRequest"]==400 and all(snap[k]=="healthy" for k in
                ("web","edge","api","simulation","postgres","forever-market")), "Incorrect DEV release")
    pinned(root/"reference.json","fc8b619580f132093de3f45842cf9cb8a5252756ee7b139b139413fef07133ed")
    reference = read(root,"reference")
    proof = native(root)
    views = read(root,"ui/forever-loksey-dev")
    require(len(views)==4,"Incomplete UI run")
    for spec,target in product(SPECS,(1,3)):
        key = f"{spec}-{target}"
        old,now = (read(root,phase+"/"+key) for phase in ("before","after"))
        base,loksey,doan = reference["cases"][key]["rows"]
        best = max((loksey,doan),key=lambda r:r["dps"])
        active = target==1
        require(loksey["samples"]==loksey["restored"] and (loksey["removed"]!=loksey["samples"])==active
                and loksey["bonus"]["identicalFights"]==(0 if active else 750)
                and best["id"]==(274292 if active else 274293),"Different conditional winner")
        require(old["revision"]==OLD and old["native"]=={"unsupported":True}
                and now==old | {"revision":NEW,"native":proof[key]}
                and now["engineRevision"]==reference["reference"] and now["source"]=="loot"
                and now["locations"]==["scarlet-monastery"] and now["slots"]==[16] and now["budgetCopper"]==0
                and now["mode"]=="full" and now["domainExhausted"] and now["simulationFights"]==2250
                and now["visited"]==int(now["domainSize"])==now["scored"]==3,"Changed results or search domain")
        win = now["bestDps"]
        swap, = win["changes"]
        require(swap["slot"]=="Ranged" and swap["oldItem"]=={} and swap["item"]=={"id":best["id"]}
                and swap["acquisition"]=="loot" and not win["lots"] and not win["purchases"] and win["copper"]==0
                and [(s["npcId"],s["location"]) for s in swap["sources"]]==[(3974 if active else 6487,"scarlet-monastery")]
                and abs(now["baselineDps"]-base["dps"])<1e-8 and abs(win["dps"]-best["dps"])<1e-8
                and abs(win["gain"]-best["dpsPerUnit"])<1e-8
                and abs(win["gainStandardError"]-best["standardError"])<1e-8,"Different primary measurement")
        creature = "Beast" if active else "Dragonkin"
        view, = [v for v in views if (v["spec"],v["creature"])==(spec,creature)]
        browser(root,view,now,spec,creature)
    domain = {274292:[s+" / ranged / Локси" for s in SPECS]}
    coverage(root,domain,write,items=755,placements=1907,previous=PREVIOUS)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("--write",action="store_true")
    args=parser.parse_args()
    audit(args.root,args.write)
    print("PASS")
