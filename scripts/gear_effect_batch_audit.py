"""Audit per-profile evidence without treating an unchanged DPS trace as proof of effect support."""
import csv
from pathlib import Path
import json
from math import isclose

from gear_regen_audit import read, require, pinned

ACTIVE={11750,13937,17780,22268,274609,280032,280071}


def audit(root):
    root=Path(root)
    pinned(root/"remaining.csv","62f9528aae4ac26e3d25c9ef818858f7e870763aa4a987c04fa161dcfd653bbd")
    with (root/"remaining.csv").open(encoding="utf-8-sig") as src:
        items={int(r[0]):r[1] for r in list(csv.reader(src,delimiter=";"))[1:]}
    require(len(items)==53,"Unexpected initial pool")
    for folder in ("ref","native"):
        require({int(p.stem) for p in (root/folder).glob("*.json")}==set(items),"Incomplete batch")
    active=set()
    for i in items:
        a,b=[read(root/f,str(i)) for f in ("ref","native")]
        require(a["id"]==b["id"]==i and a["slot"]==b["slot"] and a["spec"]==b["spec"]
                and a["sources"] and a["effects"] and a["item"]==b["item"] and a["samples"]==b["starts"]==750
                and a["primaryDps"]>0 and b["dps"]>0 and b["observed"]==b["restored"]==b["after"],
                f"Different item, slot or stats for {i}")
        if a["primary"]!=a["stripped"]:
            require(a["identicalFights"]<750,"Identical samples for changed effect")
            active.add(i)
        else:
            require(a["identicalFights"]==750 and a["standardError"]==a["dpsPerUnit"]==0,"False effect gain")
    require(active==ACTIVE,"Changed active effects")
    events=read(root,"primary-events")
    require(set(map(int,events))==active and all(any(r.values()) for r in events.values()),"Missing events")
    for i in (11750,17780,274609,280032):
        require(sum(t.get("damage",0) for a in events[str(i)]["actions"] for t in a["targets"])>0,"No proc damage")
    for i in (13937,22268,280071):
        require(any(0<seconds<=120 and casts>0 for _,seconds,casts in events[str(i)]["auras"]),"No aura")
    _,count,gain=events["17780"]["resources"][0]
    require(count>0 and gain==104*count,"Different mana return")
    checks=read(root,"casters")
    require({x["id"] for x in checks}=={11750,17780,22268} and len(checks)==3,"Missing caster rows")
    for r in checks:
        i=r["id"]
        ref=read(root/"ref",str(i))
        base=read(root/"native",str(i))
        require(r["trial"]==base["trial"] and r["item"]==ref["item"] and r["after"]!=base["after"]
                and len(r["rolls"])==750 and r["actual"]>0,"Caster controls differ")
        expected=actual=total=damage=0
        for meter,fire,shadow in r["rolls"]:
            require(meter["casts"]>0 and 0<=meter["hits"]<=meter["casts"],"Invalid trigger count")
            expected+=meter["threat"]
            actual+=meter["hits"]
            total+=meter["casts"]
            if i==22268:
                require(fire is None and shadow is None and isclose(meter["threat"],.08*meter["casts"]),
                        "Invalid emblem trigger")
            else:
                proc=fire if i==11750 else shadow
                require((shadow if i==11750 else fire) is None and
                        (proc or {}).get("casts",0)==meter["hits"],"Crossed spell counters")
                if proc:
                    require(proc["hits"]+proc["misses"]==proc["casts"] and proc["crits"]<=proc["hits"],
                            "Invalid cast count")
                    damage+=proc["damage"]
        require([expected,actual,total,damage]==[r[k] for k in ("expected","actual","total","damage")]
                and abs(actual-expected)<5*expected**.5,"Caster proc rate mismatch")
    timed = read(root, "timed")
    require(len(timed) == 4 and {r["id"] for r in timed} == ACTIVE - {11750,17780,22268},
            "Missing timed controls")
    for r in timed:
        i = r["id"]
        b = read(root/"native", str(i))
        swap = read(root/"swaps", str(i))
        require(all(r[k] == b[k] for k in ("trial","item","spec","slot")) and
                b["after"] != r["after"] and swap["changes"] == {r["slot"]:i} and
                swap["iterations"] == len(r["rolls"]) == 750 and
                isclose(swap["dps"], b["dps"] + r["delta"]), "Different timed comparison")
        damage = opportunities = activations = shocks = 0
        for head, flame, meter, shock, strike, burn in r["rolls"]:
            require([bool(head),bool(flame),bool(meter or shock),bool(strike or burn)] ==
                    [i == x for x in (13937,280071,280032,274609)], "Crossed timed control")
            if i in (13937,280071):
                require((head or flame)["casts"] == 1 and (not flame or flame["hits"] == 1), "Use window")
            elif i == 274609:
                require(strike["casts"] == 1 == strike["hits"] + strike["misses"] and
                        (burn or {}).get("hits",0) == 5 * strike["hits"], "Wrong periodic damage")
                damage += strike["damage"] + (burn or {}).get("damage",0)
            else:
                require(meter["casts"] > 0 and 0 <= (shock or {}).get("casts",0) <= meter["hits"] <= meter["casts"],
                        "Wrong shock count")
                opportunities += meter["casts"]
                activations += meter["hits"]
                shocks += (shock or {}).get("casts",0)
                damage += (shock or {}).get("damage",0)
        require(damage == r["damage"] and (damage > 0) == (i in (274609,280032)), "Wrong damage total")
        if i == 280032:
            for n, actual, p in ((opportunities,activations,.15),(activations,shocks,.75)):
                require(abs(actual-n*p) < 5*(n*p*(1-p))**.5, "Shock frequency drift")
    return items
