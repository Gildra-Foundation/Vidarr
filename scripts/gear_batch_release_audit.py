"""Reconcile one DEV rollout with raw rotation controls, full rankings and browser evidence."""
from collections import defaultdict
from itertools import product
from math import isclose

from gear_effect_batch_audit import ACTIVE, audit as effects
from gear_regen_audit import read, require
from gear_utility_audit import coverage
from gear_hide_audit import NEW as OLD

NEW = "97e4b5a693337d2ae1b63bd9c90c7d1a77a068ae"
WEB = "wowarcana-dev-web:" + NEW[:9]
PREVIOUS = (("forever-coverage","7059059e1c8e78b974cec4ed92e5726d7861f87e8a9be2b63713b1897b759e47"),
            ("remaining","62f9528aae4ac26e3d25c9ef818858f7e870763aa4a987c04fa161dcfd653bbd"))
PENDING = {3456,5198,9492,11808,13353,13382,18354,273840,276743}
ALTERNATE = {9419,10844,18082,18396,273003}


def measurements(root):
    batch = root/"batch"
    items = effects(batch)
    domain = defaultdict(list)
    def add(i, spec, slot):
        race = {"druid-balance":"Night Elf","shaman-elemental":"Dwarf","warrior-fury-orc-control":"Orc"}.get(spec,"Human")
        domain[i].append(f"{spec} / {slot} / {race}")
    violet = read(batch,"violet-native-violet")["rows"]
    require(len(violet)==10 and len({s for s,*_ in violet})==10, "Missing class controls")
    for spec,i,slot,*hashes in violet:
        r, = read(root/"profiles",spec)["rows"]
        require(i in (9394,273044) and r["spec"]==spec and r["id"]==i and r["slot"]==slot and
                hashes==[r["row"],r["trial"],r["after"]] and r["samples"]==r["nativeSamples"]==750 and
                r["after"]==r["injected"]==r["diagnostic"] and r["primary"]==r["stripped"], "Violet controls")
        add(i,spec,slot)
    for i in ALTERNATE | PENDING | {273041}:
        trigger = read(root/"events", str(i))
        base = read(batch/"ref", str(i))
        require(trigger["primary"]==base["primary"]==trigger["stripped"] and
                trigger["request"]==base["request"] and trigger["native"]["after"]==read(batch/"native",str(i))["after"],
                "Changed event probe")
    require(read(root/"events","13353")["events"]["pets"]==[0] and
            max(read(root/"events","18354")["events"]["pets"])>0, "Incorrect guardian measurement")
    for folder,count in (("preview",23),("swaps",19)):
        paths=list((batch/folder).glob("*.json"))
        require(len(paths)==count, "Missing comparisons")
        for path in paths:
            i = int(path.stem)
            swap = read(batch/folder,path.stem)
            n = read(batch/"native",path.stem)
            if i in ALTERNATE:
                alt = read(root/"events",path.stem+"-alternate")
                n = alt["native"]
                require(alt["events"]["complete"]>0 and alt["events"]["harmful"]==0 and
                        read(root/"events",path.stem)["events"]["harmful"]>0 and
                        alt["primary"]==alt["stripped"] and alt["item"]==read(batch/"ref",path.stem)["item"]
                        and n["observed"]==n["after"]==n["restored"] and n["starts"]==750
                        and swap["noHarmfulSpellCasts"],"Invalid spell exclusion")
            if i==273041:
                require(read(root/"events",path.stem)["events"]["taken"]==0 and swap["noIncomingMelee"],
                        "Unexpected incoming hit")
            require(swap["changes"]=={n["slot"]:i} and swap["iterations"]==750 and swap["preset"]==n["spec"]
                    and isclose(swap["baseline"]+swap["gain"],swap["dps"]) and
                    (i in ACTIVE or isclose(n["dps"],swap["dps"])), "Wrong swap")
            add(i,n["spec"],n["slot"])
    require(set(items)-set(domain)==PENDING and len(domain)==44 and sum(map(len,domain.values()))==52,
            "Unverified effect included")
    return domain


def audit(root,write=False):
    domain=measurements(root)
    expected={str(i) for i in ACTIVE}|{"mage-fire","priest-shadow","warlock-destruction","orc"}
    for phase in ("before","after","rank"):
        require({p.stem for p in (root/phase).glob("*.json")}==expected,"Incomplete full searches")
    for key in expected:
        first,last,rank=[read(root/f,key) for f in ("before","after","rank")]
        require(first["revision"]==OLD and last["revision"]==NEW and
                first==last | {"revision":OLD, **({"native":first["native"]} if "native" in first else {})}
                and last["domainExhausted"] and last["visited"]==int(last["domainSize"])
                and last["scored"]==len(rank["rows"])+1 and last["simulationFights"]==750*last["scored"]
                and last["foreignGuestHTTP"]==404 and isclose(last["baselineDps"],rank["baseline"]), "Search drift "+key)
        best=max((r for r in rank["rows"] if r["dpsPerUnit"]>1.96*r["standardError"]),
                 key=lambda r:r["dps"],default=None)
        changes=last["bestDps"]["changes"]
        require([c["item"]["id"] for c in changes]==([best["id"]] if best else []) and
                isclose(last["bestDps"]["gain"],best["dpsPerUnit"] if best else 0,abs_tol=1e-8), "Wrong winner "+key)
        if key=="274609":
            require(not best and "native" not in last,"Crown incorrectly recommended")
        elif key in ("13937","11750","17780"):
            require(last["native"] == {"unsupported":True}, "Synthetic empty main hand")
            equipped = read(root/"occupied",key)
            other = read(root/"occupied-rank",key)
            pick, = equipped["bestDps"]["changes"]
            winner=max((r for r in other["rows"] if r["dpsPerUnit"]>1.96*r["standardError"]),key=lambda r:r["dps"])
            matched=read(root,"matched")[key]
            require(matched["start"]==(22383 if key=="17780" else 18873) and matched["after"]==winner["sha"]
                    and isclose(matched["dps"]-matched["baseline"],matched["dpsPerUnit"],abs_tol=1e-8)
                    and (abs(matched["dpsPerUnit"])<=1.96*matched["standardError"] if key=="11750" else
                         matched["dpsPerUnit"]*equipped["native"]["gain"]>0), "Unexplained baseline change")
            require(equipped["revision"]==NEW and equipped["foreignGuestHTTP"]==404 and
                    equipped["domainExhausted"] and equipped["visited"]==int(equipped["domainSize"]) and
                    equipped["scored"]==len(other["rows"])+1 and equipped["simulationFights"]==750*equipped["scored"]
                    and pick["oldItem"]=={"id":14151} and pick["item"]=={"id":int(key)} and
                    winner["id"]==int(key) and isclose(equipped["baselineDps"],other["baseline"]) and
                    isclose(equipped["bestDps"]["gain"],winner["dpsPerUnit"]) and
                    equipped["native"]==read(root/"batch/swaps",key),"Wrong equipped comparison "+key)
        elif key=="280071":
            require(best["id"]==280065 and last["native"]=={"unsupported":True},"Wrong competing trinket")
        else:
            local=(read(root/"batch/swaps",key) if key.isdigit() else read(root/"batch","violet-preview")[key])
            require(first["native"]=={"unsupported":True} and last["native"]==local,"Wrong DEV comparison "+key)
    ui=read(root/"ui","forever-batch-effects-dev")
    require(len(ui)==2,"Incomplete browser controls")
    for report,key,state in zip(ui,("274609","22268"),("crown","emblem")):
        live=read(root/"after",key)
        require(all(report.get(k)==live.get(k) for k in ("native","bestDps","revision","scored","foreignGuestHTTP"))
                and len(report["rows"])==4 and {(r["lang"],r["width"]) for r in report["rows"]}==
                set(product(("ru","en"),(390,1440))),"Different browser result")
        for r in report["rows"]:
            shot=root/"ui"/f'forever-batch-effects-{state}-{r["lang"]}-{r["width"]}.png'
            require(not r["errors"] and not r["overflow"] and not r.get("clipped") and
                    ("Δ" in r["line"])==(state=="emblem") and shot.read_bytes().startswith(b"\x89PNG") and
                    shot.stat().st_size>5000,"Broken browser capture")
    coverage(root,domain,write,items=919,placements=2467,previous=PREVIOUS)
