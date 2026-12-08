"""Read-only cross-edition evidence checks. Never deploy or authorize a release."""
import hashlib
import json
import math
from pathlib import Path
import sys

CLASSES=set("druid hunter mage paladin priest rogue shaman warlock warrior".split())
RAIDS={"barrow-deeps","hyjal-summit","onyxias-lair"}
SCREENS={(lang,w) for lang in ("ru","en") for w in (390,1440)}


ROLE_ENGINE="SimulationCraft 1210-01 · 2353129"
ROLE_BUILD="12.1.7.71319"


def role_parity(report):
    controls={"66":66,"73":73,"104":104,"250":250,"268":268,"581":581,
              "extended9":66,"extended10":104,"extended11":581,"extended13":268,"extended17":250}
    rows=report["rows"]
    pairs={(name,profile) for name in controls for profile in ("melee","magic")}
    if len(rows)!=len(pairs) or {(r["direct"]["control"],r["direct"]["profile"]) for r in rows}!=pairs:
        return False
    first,market,invalid,repeated=report["variants"]
    if not (first==repeated and first["build"]==first["echo"]==ROLE_BUILD and first["engine"]==ROLE_ENGINE
            and first["status"]==200 and first["item"]==market["item"]==281029 and first["level"]==334
            and not first["error"] and market["error"] and market["status"]==200 and market["level"]==0
            and market["build"] is market["echo"] is None and not market["engine"]
            and invalid["status"]==503 and invalid["build"]=="12.1.5.00001" and invalid["echo"] is None):
        return False
    newer=set()
    for row in rows:
        native,tank=row["direct"],row["tank"]
        extended=native["control"].startswith("extended")
        if not (native["engine"]=="2353129" and row["engine"]==ROLE_ENGINE and row["echo"]==ROLE_BUILD
                and row["status"]==201 and native["exit"]==0 and native["spec"]==controls[native["control"]]
                and native["slots"] in (15,16) and not any(native[k] for k in ("extra","missing","uncertain"))
                and native["iterations"]==row["iterations"]==750 and native["sampleCount"]==tank["samples"]==749
                and native["profile"]==tank["profile"] and 0<=native["deaths"]==tank["deaths"]<=749
                and bool(native["newItems"])==extended and (row["oldExit"]!=0)==extended):
            return False
        newer.update(native["newItems"])
        for key in ["dtps","healing","absorption","dtpsStandardError"]:
            v=tank[key]
            if not (math.isfinite(v) and v>=0 and math.isclose(v,native["standardError" if key=="dtpsStandardError" else key],
                                                              rel_tol=0,abs_tol=1e-6)):
                return False
        if not tank["deaths"] and (native["elapsed"]!=120 or not math.isclose(
                native["damage"]/120,tank["dtps"],rel_tol=0,abs_tol=1e-6)):
            return False
    return newer=={281029,281215,281236}


def role_swaps(report, swaps):
    controls={int(r["direct"]["control"]) for r in report["rows"] if r["direct"]["control"].isdigit()}
    base={(int(r["direct"]["control"]),r["tank"]["profile"]):r["tank"] for r in report["rows"]
          if r["direct"]["control"].isdigit()}
    if not (len(swaps)==len(controls)==6 and {m["spec"] for m in swaps}==controls):
        return False
    for model in swaps:
        rows=model["measured"]
        if not rows or len({r["slotType"] for r in rows})!=len(rows) or model["checked"]["executions"]!=2*(len(rows)+1):
            return False
        for row in rows:
            if not (row["slotType"] in {"NECK","FEET","WRIST"} and row["currentItemId"]>0
                    and row["itemId"]>0 and row["currentItemId"]!=row["itemId"]
                    and len(row["tank"])==2 and {t["before"]["profile"] for t in row["tank"]}=={"melee","magic"}):
                return False
            for t in row["tank"]:
                a,b=t["before"],t["after"]
                if not (t["engine"]==ROLE_ENGINE and a==base[model["spec"],a["profile"]]
                        and b["profile"]==a["profile"] and b["samples"]==749
                        and type(b["deaths"])==int and 0<=b["deaths"]<=749 and
                        all(math.isfinite(b[k]) and b[k]>=0 for k in ("dtps","dtpsStandardError","healing","absorption"))):
                    return False
    return True


def role_routes(swaps, extra, decisions):
    if (len(extra)!=5 or {r["spec"] for r in extra}!={66,104,250,268,581}
            or len(swaps)!=6 or len(decisions)!=17):
        return False
    expected=[]
    for controls,empty in ((swaps,False),(extra,True)):
        for model in controls:
            if len(model["measured"])!=(1 if empty else 2) or model["checked"]["executions"]!=(4 if empty else 6):
                return False
            for t in model["measured"]:
                if empty and (t["currentItemId"],t["itemId"],t["slotType"])!=(0,251142,"NECK"):
                    return False
                if len(t["tank"])!=2 or {z["before"]["profile"] for z in t["tank"]}!={"magic","melee"}:
                    return False
                encounters=[]
                for z in t["tank"]:
                    a,b=z["before"],z["after"]
                    if z["engine"]!=ROLE_ENGINE or a["profile"]!=b["profile"]:
                        return False
                    for reading in (a,b):
                        if (reading["samples"]!=749 or type(reading["deaths"])!=int or not 0<=reading["deaths"]<=749
                                or not all(math.isfinite(reading[k]) and reading[k]>=0
                                           for k in ("dtps","dtpsStandardError","healing","absorption"))):
                            return False
                    if a["deaths"] or b["deaths"]:
                        encounters.append(dict(profile=a["profile"],kind="deaths"))
                    else:
                        delta=b["dtps"]-a["dtps"]
                        margin=1.96*(a["dtpsStandardError"]+b["dtpsStandardError"])
                        kind="uncertain" if abs(delta)<=margin else "lower" if delta<0 else "higher"
                        encounters.append(dict(profile=a["profile"],kind=kind,delta=delta,margin=margin))
                expected.append(dict(spec=model["spec"],extra=empty,itemId=t["itemId"],slot=t["slotType"],
                                    eligible=all(e["kind"] in {"lower","uncertain"} for e in encounters),encounters=encounters))
    return decisions==expected and {(d["spec"],d["itemId"]) for d in decisions if not d["eligible"] and
                                    not d["extra"]}=={(268,159327),(581,159327)}


def confirmed(winner,base,budget):
    cost=winner["copper"]
    purchases=winner["purchases"]
    return (0<=cost<=budget and sum(x["copper"] for x in purchases)==cost and
            len(set(winner["lots"]))==len(winner["lots"])==len(purchases) and
            sorted(winner["lots"])==sorted(x["id"] for x in purchases) and
            math.isclose(winner["dps"]-base,winner["gain"],abs_tol=1e-7) and
            winner["gain"]>1.96*winner["gainStandardError"]>=0 and bool(winner["changes"]))


def crafting_matches(report):
    rows=report["rows"]
    direct=report["direct"]
    if len(rows)!=4 or len(direct)!=12:
        return False
    if {(r["iterations"],r["source"]) for r in rows}!={(n,s) for n in (100,750) for s in ("inventory","personal-vault")}:
        return False
    samples={(r["iterations"],r["seconds"],r["targets"],r["label"]):r["dps"] for r in direct}
    if len(samples)!=12 or any(r["engine"]!="18428cd" or not math.isfinite(r["dps"]) or r["dps"]<=0 for r in direct):
        return False
    for row in rows:
        if not (row["itemId"]==240949 and row["itemLevel"]==331 and row["currentItemId"]==0 and
                row["slotType"]=="FINGER_1" and row["verification"]=="simulated" and row["planCost"]==0 and
                row["engine"].endswith(" · 18428cd") and row["bonusIds"]==[12214,13667,12497,13751,14001,8791,13836]
                and row["modifiers"]==[dict(type=29,value=32),dict(type=30,value=40)]):
            return False
        for seconds,targets in ((120,1),(60,5)):
            key=row["iterations"],seconds,targets
            before,after,quality=(samples[key+(name,)] for name in ("empty","variant","withQuality"))
            if not (quality==after>before):
                return False
            if targets==1 and (row["baseline"]!=before or not math.isclose(after-before,row["deltaDps"],rel_tol=0,abs_tol=1e-7)):
                return False
            if targets==5 and (row["planSource"]!=row["source"] or
                    not math.isclose(after-before,row["aoe"],rel_tol=0,abs_tol=1e-7)):
                return False
        if row["source"]=="inventory":
            if row["fastSource"]!="inventory" or row["cheapSource"]!="inventory":
                return False
            if row["iterations"]==100:
                if row["dpsSource"]!="the-blinding-vale:mythic-plus:10" or not row["dungeonDelta"]>row["deltaDps"]:
                    return False
            elif row["dpsSource"]!="inventory" or not row["deltaDps"]>row["dungeonDelta"]:
                return False
    return True


def price_matches(run, snapshot):
    if (run["house"],run["region"],run["marketUpdated"])!=(snapshot["house"],snapshot["region"],snapshot["updated"]):
        return False
    lots={x["id"]:x for x in snapshot["auctions"]}
    if not lots or len(lots)!=len(snapshot["auctions"]):
        return False
    for goal in ("bestDps","bestValue"):
        winner=run[goal]
        if not confirmed(winner,run["baselineDps"],run["budgetCopper"]):
            return False
        wanted=[c["item"] for c in winner["changes"] if c["acquisition"]=="market"]
        for purchase in winner["purchases"]:
            lot=lots.get(purchase["id"])
            if not lot or lot["buyout"]!=purchase["copper"] or lot["quantity"]!=purchase["quantity"]:
                return False
            item=lot["item"]
            variant={"id":item["id"]}
            if item.get("bonus_lists"):
                variant["randomSuffix"],=item["bonus_lists"]
            if variant not in wanted:
                return False
            wanted.remove(variant)
        if wanted or (winner["copper"] and not math.isclose(winner["gainPerGold"],
                winner["gain"]*10000/winner["copper"],rel_tol=1e-10)):
            return False
    return True


def matches_replay(run, goal, replay):
    winner=run[goal]
    index={"Neck":"1","Finger1":"10"}
    swaps={index[c["slot"]]:c["item"] for c in winner["changes"]}
    return (replay["spec"]==run.get("spec","mage-fire") and replay["goal"]==goal and
            len(swaps)==len(winner["changes"]) and replay["changes"]==swaps and
            all(math.isclose(x,y,abs_tol=1e-8,rel_tol=0) for x,y in (
                (run["baselineDps"],replay["baseline"]),(winner["dps"],replay["dps"]),
                (winner["gain"],replay["gain"]),(winner["gainStandardError"],replay["standardError"]))))


def verified_load(data, count, live):
    rows=data["rows"]
    return (len(rows)==data["users"]==count and data["peak"]==2 and
            {r["index"] for r in rows}==set(range(count)) and any(r["refused"]>0 for r in rows) and
            all(r["starts"]==1 and r["status"]=="completed" and not r.get("error")
                and r["posts"]==r["refused"]+1 and 0<=r["waitMs"]<=r["endMs"]<=data["elapsedMs"] for r in rows)
            and (not live or (all(r["coverage"]["instancesChecked"]>0 for r in rows)
                             and sum(r["coverage"]["executions"] for r in rows)>0)))


def raid_coverage(location, source, run):
    # This gate measures encounter coverage, not just the presence of a raid in the database.
    encounters=set(location["encounters"])
    npcs={(n["id"],n["name"]) for n in location["matchingNpcs"] if n["zoneId"]==source["zoneId"]}
    drops={(d["id"],d["npcId"],d["boss"]) for d in source["drops"]}
    if not (encounters and location["status"]=="verifiedDrops" and source["kind"]=="raid"
            and location["source"]==source["source"] and source["source"].startswith("https://")
            and len(drops)==location["counts"]["verified"]==location["total"]
            and {boss for _,_,boss in drops}==encounters and all((npc,boss) in npcs and
                location["identifiers"][boss].get("creatureId")==npc for _,npc,boss in drops)):
        return False
    winner=run["bestDps"]
    return (run["source"]=="loot" and run["engine"]=="WoWSims Forever" and run["domainExhausted"]
            and confirmed(winner,run["baselineDps"],0) and all(
                change["acquisition"]=="loot" and change["sources"] and all(
                    src["kind"]=="raid" and [src["location"]]==run["locations"]
                    and src["evidence"]==source["source"] and src["zoneId"]==source["zoneId"]
                    and (change["item"]["id"],src["npcId"],src["boss"]) in drops
                    for src in change["sources"]) for change in winner["changes"]))


def route_coverage(table, probes):
    expected={(slug,d["id"],d["npcId"]):d.get("friendly",[])
              for slug,source in table["sources"].items() for d in source["drops"]}
    actual=[]
    seen=set()
    for row in probes["rows"]:
        if row["id"] in seen or len(row["sampleHash"])!=64 or not row["routes"]:
            return False
        seen.add(row["id"])
        side={1:"alliance",2:"horde"}[row["faction"]]
        for slug,npc in row["routes"]:
            pair=(slug,row["id"],npc)
            if pair not in expected or side in expected[pair]:
                return False
            actual.append(pair)
    return bool(expected) and not probes["missing"] and len(actual)==len(set(actual)) and set(actual)==set(expected)


def native_probe(r, expected, race, repeat):
    from re import fullmatch
    orc=r["spec"]=="warrior-fury-orc-control"
    faction="horde" if orc else "alliance"
    routes=sorted([slug,npc] for (slug,npc),blocked in expected[r["id"]].items() if faction not in blocked)
    return (type(r["id"]) is int and orc==(r["id"]==9398) and r["race"]==race and
            routes and sorted(r["routes"])==routes and r["stats"] and
            all(type(v) in (int,float) and math.isfinite(v) for v in r["stats"].values()) and
            r["iterations"]==(64 if repeat else 750) and
            r["direct"]==r["probe"] and fullmatch("[a-f0-9]{64}",r["direct"]))


def vault_export_week(report, control):
    from datetime import datetime
    week=report["week"]
    start=week["startAt"]
    end=int(datetime.fromisoformat(week["resetAt"].replace("Z","+00:00")).timestamp()*1000)
    stale,boundary,fresh=report["rows"]
    expected,=[r for r in control["rows"] if r["source"]=="personal-vault"]
    return (abs(end-start-604800000)<=7200000 and stale["name"]=="stale" and
            stale["exportedAt"]==start-60000 and start<=stale["importedAt"]<end and
            stale["rejected"]=="vault_week_unverified" and "deltaDps" not in stale and
            boundary["name"]=="reset" and boundary["exportedAt"]==start and
            fresh["name"]=="fresh" and fresh["exportedAt"]>start and
            all(start<=r["exportedAt"]<=r["importedAt"]<end and r["source"]=="personal-vault" and
                r["id"]==expected["itemId"] and r["slot"]==expected["slotType"] and
                r["bonusIds"]==expected["bonusIds"] and r["modifiers"]==expected["modifiers"] and
                r["engine"]==boundary["engine"] and r["engine"].startswith("SimulationCraft ") and
                r["deltaDps"]==expected["deltaDps"]>0 and r["marginPercent"]==expected["marginPercent"]
                for r in (boundary,fresh)))


def secondary_coverage(proof, table, audit):
    from collections import Counter
    from re import fullmatch
    if not (proof["catalog"]==table["catalog"]==audit["catalog"] and
            set(proof["locations"])==set(table["sources"])-RAIDS and len(proof["locations"])==28):
        return False
    pairs=set()
    totals=Counter()
    for slug,zone in proof["locations"].items():
        summary=audit["locations"][slug]["secondary"]
        counts=zone["counts"]
        if not (summary=={k:zone[k] for k in ("source","counts","sha256")}
                and fullmatch("https://playfulls[.]com/loot-tables/dungeons/[a-z-]+",zone["source"])
                and fullmatch("[0-9a-f]{64}",zone["sha256"])
                and sum(counts.values())==zone["total"] and
                counts.get("additional",0)==len(zone["additions"])):
            return False
        rejected=Counter(reason for _,_,reason in zone["rejected"])
        if rejected!={k:v for k,v in counts.items() if k not in ("existing","alreadyReviewed","additional")}:
            return False
        live=sorted([d["id"],d["npcId"]] for d in table["sources"][slug]["drops"]
                    if d.get("evidence")==zone["source"])
        if live!=zone["additions"] or any(i<=0 or npc<=0 for i,npc in live):
            return False
        pairs.update((slug,i,npc) for i,npc in live)
        totals.update(counts)
    return (len(pairs)==totals["additional"]==232 and len({i for _,i,_ in pairs})==105
            and sum(totals.values())==1754 and totals["existing"]==759 and totals["alreadyReviewed"]==86)


def native_vectors(table, report, revision, loot_hash):
    from collections import Counter
    races={"druid-balance":"Night Elf","shaman-elemental":"Dwarf","warrior-fury-orc-control":"Orc",
           **{spec:"Human" for spec in ("hunter-marksmanship","mage-fire","paladin-retribution",
              "priest-shadow","rogue-combat","warlock-destruction","warrior-fury")}}
    slots=set("head waist finger2 finger1 feet wrist neck trinket2 back chest trinket1 shoulders legs hands".split())
    expected={}
    for slug,zone in table["sources"].items():
        if slug not in RAIDS:
            for d in zone["drops"]:
                expected.setdefault(d["id"],{})[slug,d["npcId"]]=d.get("friendly",[])
    rows=report["rows"]
    checked={r["id"] for r in rows}
    omitted=report["excluded"]
    if not (report["revision"]==revision and report["catalog"]==table["catalog"] and
            report["loot"]==loot_hash and report["seed"]==3241701 and report["seconds"]==120 and
            len(rows)==len(checked)==399 and len(expected)==926 and
            {str(i) for i in set(expected)-checked}==set(omitted) and checked<=set(expected) and
            Counter(omitted.values())=={"Weapon or ranged slot":292,"Conditional effect or set":187,
                "Extra scaling effects":14,"StatBonusArmor has no verified market conversion for spec":23,
                "StatSpellPiercing has no verified market conversion for spec":11} and
            {r["slot"] for r in rows}==slots and {r["spec"] for r in rows}==set(races)):
        return False
    seen=set()
    for r in rows:
        if not native_probe(r,expected,races[r["spec"]],r["spec"] in seen):
            return False
        seen.add(r["spec"])
    return True


def same_continuation(control, resumed):
    keys=("source","revision","engineRevision","slots","locations","mode","marketUpdated","expiresAt",
          "house","region","budgetCopper","baselineDps","bestDps","bestValue","native","nativeValue",
          "domainExhausted","scored")
    return (resumed["checkpoint"]=="simulate" and resumed["stopped"]=="cancelled" and resumed["continuation"]=="done"
            and resumed["foreignStop"]==resumed["foreignRead"]==404
            and resumed["foreignResume"]==resumed["duplicate"]==400
            and resumed["result"]=={k:control[k] for k in keys})


def native_match(run, row, goal, revision):
    check=row["presetCheck"]
    slots={"1":"neck","10":"finger1"}
    return (matches_replay(run,goal,row) and check==run["native" if goal=="bestDps" else "nativeValue"]
            and check["preset"]==row["spec"] and check["engine"]=="ForeverSims" and check["revision"]==revision
            and all(set(item)=={"id"} for item in row["changes"].values())
            and check["changes"]=={slots[k]:item["id"] for k,item in row["changes"].items()}
            and check["emptySlots"]==[slots[k] for k in row["changes"]]
            and check["iterations"]==750 and check["seed"]==3241701 and check["duration"]==120
            and check["baseline"]>0 and check["dps"]>0 and check["standardError"]>=0
            and all(math.isfinite(check[k]) for k in ("gain","baseline","dps","standardError"))
            and math.isclose(check["dps"]-check["baseline"],check["gain"],abs_tol=1e-7,rel_tol=0))


def evaluate(root):
    checks={}
    inputs={}
    def read(name):
        data=(root/(name+".json")).read_bytes()
        inputs[name]=hashlib.sha256(data).hexdigest()
        return json.loads(data)
    def verify(name,fn):
        try:
            checks[name]="pass" if fn() else "unmet"
        except (OSError,ValueError,TypeError,KeyError,IndexError,AttributeError,ArithmeticError) as error:
            checks[name]="missing or invalid: "+str(error)[:150]

    def dungeons():
        audit=read("replay-final/drops")
        zones=[r for k,r in audit["locations"].items() if k not in RAIDS]
        return (len(zones)==28 and all(r["source"].startswith("https://") and
                0<r["counts"].get("verified",0)<=r["total"]==sum(r["counts"].values()) for r in zones)
                and len(audit["excluded"])==sum(r["total"]-r["counts"].get("verified",0) for r in audit["locations"].values()))
    def equipment():
        table=read("verified-loot")
        probes=read("forever-drop-equipment")
        return (table["catalog"]==probes["catalog"]==read("replay-final/drops")["catalog"]
                and probes["loot"]==inputs["verified-loot"] and probes["iterations"]>=2
                and probes["engine"]==read("replay-final/wowsims")["engine"] and route_coverage(table,probes))
    def roster():
        audit=read("replay-final/drops")["locations"]
        reference=read("raid-evidence")
        report=read("forever-roster-dev")
        rows=report["rows"]
        if not (set(reference)==RAIDS and report["origin"]=="https://dev.wowarcana.com" and len(rows)==4
                and {(r["lang"],r["width"]) for r in rows}==SCREENS):
            return False
        for slug,count in (("barrow-deeps",8),("hyjal-summit",13),("onyxias-lair",1)):
            raid=reference[slug]
            if not (raid["rosterSource"]=="https://foreverdb.net/raids/"+slug and
                    all(raid[key]==audit[slug][key] for key in ("rosterSource","encounters","identifiers")) and
                    len(raid["encounters"])==len(raid["identifiers"])==count and
                    set(raid["encounters"])==set(raid["identifiers"])):
                return False
        return (reference["barrow-deeps"]["identifiers"]["Chillhowl"]==dict(creatureId=259867,encounterId=3491)
                and reference["hyjal-summit"]["identifiers"]["Time-Lost Battalion"].get("encounterId")==3339
                and all(r["names"]=={k:reference[k]["encounters"] for k in RAIDS} and not r["errors"]
                        and r["overflow"]==0 and
                        (root/f"forever-roster-{r['lang']}-{r['width']}.png").stat().st_size>10000 for r in rows))
    def raids():
        audit=read("replay-final/drops")
        if any(audit["locations"][k]["status"]!="verifiedDrops" for k in RAIDS):
            return False
        table=read("verified-loot")
        runs=read("forever-raids-dev")
        smoke=read("dev-smoke")
        engine=read("replay-final/wowsims")["engine"]
        return (table["catalog"]==audit["catalog"] and set(runs)==RAIDS and all(
            runs[k]["locations"]==[k] and runs[k]["revision"]==smoke["foreverWorker"]
            and runs[k]["engineRevision"]==engine and
            raid_coverage(audit["locations"][k],table["sources"][k],runs[k]) for k in RAIDS))
    def native():
        rows=read("replay-final/foreversims")
        return (len(rows)==18 and {(r["preset"].split("-")[0],r["neckRemovedForControl"]) for r in rows}==
                {(c,b) for c in CLASSES for b in (True,False)} and all(
                    r["engine"]=="ForeverSims" and r["iterations"]>=750 and r["changes"] and
                    math.isclose(r["dps"]-r["baseline"],r["gain"],abs_tol=1e-7) for r in rows))
    def nine():
        ref=read("replay-final/wowsims")
        by_spec={r["spec"]:r for r in ref["rows"]}
        runs=read("forever-nine-dev")
        if not (len(runs)==len(by_spec)==9 and set(by_spec)=={r["spec"] for r in runs} and
                {s.split("-")[0] for s in by_spec}==CLASSES and ref["catalog"]==read("replay-final/drops")["catalog"]):
            return False
        for run in runs:
            row=by_spec[run["spec"]]
            w=run["bestDps"]
            if not (run["foreignGuestHTTP"]==404 and run["engineRevision"]==ref["engine"] and run["domainExhausted"] and run["slots"]==[1]
                    and run["source"]=="loot" and run["baselineDps"]==row["baseline"] and row["unmodified"]>0
                    and row["winner"]["dps"]==row["replay"] and row["exhaustive"]
                    and confirmed(w,run["baselineDps"],0) and confirmed(row["winner"],row["baseline"],0)
                    and all(c["slot"]=="Neck" and c["acquisition"]=="loot" and c["sources"] and
                            all(s["location"] in run["locations"] for s in c["sources"]) for c in w["changes"])):
                return False
        return True
    def direct():
        doc=read("forever-winner-replay")
        mixed=read("forever-mixed-dev")
        runs=read("forever-nine-dev")
        rows=doc["rows"]
        revision=read("replay-final/foreversims")[0]["revision"]
        if not (doc["revision"]==mixed["revision"] and doc["engine"]==mixed["engineRevision"] and doc["iterations"]==750 and
                doc["seed"]==3241701 and len(rows)==11 and len(runs)==9 and
                native_match(mixed,rows[0],"bestDps",revision) and native_match(mixed,rows[1],"bestValue",revision)):
            return False
        return all(native_match(run,row,"bestDps",revision) and set(row["changes"])=={"1"}
                   for run,row in zip(runs,rows[2:],strict=True))
    def vectors():
        return native_vectors(read("verified-loot"),read("replay-final/native-drops"),
                              read("replay-final/foreversims")[0]["revision"],inputs["verified-loot"])
    def native_ui():
        report=read("forever-native-ui")
        run=read("forever-mixed-dev")
        rows=report["rows"]
        return (report["revision"]==run["revision"] and report["marketUpdated"]==run["marketUpdated"]
                and report["engine"]==run["native"]["revision"]==run["nativeValue"]["revision"]
                and run["native"]["changes"]!=run["nativeValue"]["changes"]
                and len(rows)==4 and {(r["lang"],r["width"]) for r in rows}==SCREENS
                and all(r["errors"]==[] and r["overflow"]==0 and
                    (root/f"forever-native-{r['lang']}-{r['width']}.png").stat().st_size>10000 and
                    all(r["views"][key]["changes"]==run[field]["changes"] and
                        r["views"][key]["gain"]==run[field]["gain"] and "DPS · Δ" in r["views"][key]["line"]
                        for key,field in (("dps","native"),("value","nativeValue"))) for r in rows))
    def continuation():
        return same_continuation(read("forever-mixed-dev"),read("forever-mixed-resume"))
    def combined():
        run=read("forever-mixed-dev")
        w=run["bestValue"]
        return (price_matches(run,read("forever-mixed-buyouts")) and
                run["foreignGuestHTTP"]==404 and run["source"]=="combined" and
                confirmed(w,run["baselineDps"],run["budgetCopper"]) and w["copper"]>0 and
                run["slots"]==[1,10] and len(w["changes"])==2 and
                {c["slot"] for c in w["changes"]}=={"Neck","Finger1"} and
                {c["acquisition"] for c in w["changes"]}=={"loot","market"} and
                all(c["sources"] and all(s["location"] in run["locations"] and
                    s["evidence"].startswith("https://") and s["npcId"]>0 for s in c["sources"])
                    for c in w["changes"] if c["acquisition"]=="loot"))
    def rates():
        book=read("observed-rates")
        table=read("verified-loot")["sources"]
        if len(book)!=28 or set(book)!=set(table)-RAIDS:
            return False
        for location,zone in book.items():
            pairs={str(d["npcId"])+"/"+str(d["id"]) for d in table[location]["drops"]}
            if not zone["samples"] or not set(zone["samples"])<=pairs:
                return False
            for percent,kills,section,*flags in zone["samples"].values():
                if flags and (flags!=[1] or type(flags[0]) is not int):
                    return False
                if not (0<percent<=100 and type(kills) is int and kills>0 and type(section) is int and section>0):
                    return False
        rows=read("forever-positive-final")
        if len(rows)!=8:
            return False
        shown=set()
        hidden=set()
        for row in rows:
            change,=row["winner"]["changes"]
            route,=change["sources"]
            item=change["item"]["id"]
            index=str(route["npcId"])+"/"+str(item)
            rate=book[route["location"]]["samples"].get(index)
            screen=row["lang"],row["width"]
            if not rate:
                if row["observed"] is not None:
                    return False
                hidden.add(screen)
                continue
            percent,kills,_=rate[:3]
            sample=row["observed"]
            if (sample["item"]!=item or sample["npc"]!=route["npcId"] or sample["kills"]!=kills
                    or sample["percent"]!=percent or abs(sample["minutesForTen"]-1000/percent)>.050001
                    or abs(sample["minutesForTwenty"]-2000/percent)>.050001):
                return False
            shown.add(screen)
        return shown==hidden==SCREENS
    def secondary():
        return secondary_coverage(read("dungeon-crosscheck"),read("verified-loot"),read("replay-final/drops"))
    def additional():
        report=read("forever-additional-dev")
        rows=report["rows"]
        winner=report["winner"]
        change,=winner["changes"]
        source,=change["sources"]
        slug="alcaz-prison"
        sample=read("observed-rates")[slug]["samples"]["257016/276740"]
        return (sample==[32.6,3248,4] and report["observedRates"]=={slug:dict(source=slug,samples={"257016/276740":sample})}
                and report["revision"]==read("dev-smoke")["foreverWorker"]
                and report["engine"]==read("replay-final/wowsims")["engine"]
                and confirmed(winner,report["baseline"],0) and change["slot"]=="Neck" and change["acquisition"]=="loot"
                and change["oldItem"]=={"id":6723} and change["item"]=={"id":276740}
                and source["npcId"]==257016 and source["location"]==slug and
                source["evidence"]==read("dungeon-crosscheck")["locations"][slug]["source"]
                and len(rows)==4 and {(r["lang"],r["width"]) for r in rows}==SCREENS
                and all(not r["errors"] and r["overflow"]==0 and
                        math.isclose(r["minutes"],2500/sample[0],abs_tol=.05) for r in rows))
    def rare():
        report=read("forever-rare-dev")
        book=read("observed-rates")
        spot="blackrock-spire"
        sample=book[spot]["samples"]["16042/22340"]
        winner=report["winner"]
        change,=winner["changes"]
        source,=change["sources"]
        rows=report["rows"]
        return (sample==[27.2,453,18,1] and report["observedRates"]=={spot:dict(source=spot,samples={"16042/22340":sample})}
                and report["revision"]==read("dev-smoke")["foreverWorker"]
                and report["engine"]==read("replay-final/wowsims")["engine"]
                and confirmed(winner,report["baseline"],0) and change["slot"]=="Neck" and change["acquisition"]=="loot"
                and change["oldItem"]=={"id":6723} and change["item"]=={"id":22340}
                and source["npcId"]==16042 and source["location"]==spot
                and len(rows)==4 and {(r["lang"],r["width"]) for r in rows}==SCREENS
                and all(not r["errors"] and r["overflow"]==0 and
                        math.isclose(r["minutes"],2500/sample[0],abs_tol=.05) for r in rows))
    def media():
        rows=read("forever-positive-final")
        release=read("dev-smoke")["foreverWorker"]
        revision=read("replay-final/foreversims")[0]["revision"]
        return (len(rows)==8 and {(r["lang"],r["width"],r["place"]) for r in rows}==
                {(lang,width,zone) for lang,width in SCREENS for zone in ("dire-maul","scholomance")} and
                all(r["revision"]==release and r["native"]["revision"]==revision and
                    r["native"]["preset"]=="mage-fire" and r["native"]["emptySlots"]==[] and
                    r["native"]["changes"]=={"neck":r["winner"]["changes"][0]["item"]["id"]} and
                    r["state"]=="done" and r["icons"]==2 and confirmed(r["winner"],r["baseline"],0) for r in rows))
    def ui():
        rows=read("forever-ui")
        release=read("dev-smoke")["foreverWorker"]
        return (len(rows)==4 and {(r["lang"],r["width"]) for r in rows}==SCREENS and
                any(r["resumed"] for r in rows) and all(
                    r["revision"]==release and r["state"]=="done" and not r["errors"] and not r["overflow"] and r["slots"]==[1]
                    and r["exhaustive"] and r["gain"]==0 and r["changes"]==0 for r in rows))
    def retail_ui():
        report=read("retail-browser")
        for key,n in [("farm",19),("auction",10)]:
            rows=report[key]
            if len(rows)!=4*n or not all(r["status"]=="passed" for r in rows):
                return False
            if any(len({r["title"] for r in rows if r["project"]==f"{lang}-{width}"})!=n for lang,width in SCREENS):
                return False
        return True
    def healing():
        models=read("healer-swaps")
        if {r["spec"] for r in models}!={65,105,256,257,264,270,1468}:
            return False
        for model in models:
            if not model["measured"]:
                return False
            for row in model["measured"]:
                trials=row["roleGain"]["model"]["trials"]
                if len(trials)!=2:
                    return False
                for field in ("base","swap"):
                    if {(t[field]["seconds"],t[field]["targets"]) for t in trials}!={(30,1),(180,5)}:
                        return False
                    for t in trials:
                        m=t[field]
                        if not (0<=m["mana"]<=100 and m["hps"]>0 and
                                math.isclose(m["healed"]+m["absorbed"]+m["deficit"],m["incoming"],abs_tol=1e-6)):
                            return False
        return True
    def ranks():
        data=read("retail-ranks")
        return (len(data["rows"])==200 and len(data["catalyst"])==13 and
                all(len(x["items"])==5 for x in data["catalyst"]) and
                all((x["cost"]==0)==(x["freeThrough"]>=x["target"]) for x in data["rows"]))
    def inventory():
        rows=read("retail-import-check")["rows"]
        matches=[r for r in rows if r["source"] in ("personal-vault","inventory")]
        return (crafting_matches(read("retail-crafted-import")) and
                {r["source"] for r in matches}=={"inventory","personal-vault"} and
                len({(r["itemId"],tuple(r["bonusIds"]),r["deltaDps"]) for r in matches})==1 and
                all(r["verification"]=="simulated" and r["deltaDps"]>0 for r in matches))
    def tier():
        up,down=(read("retail-tier-"+name) for name in ("gain","control"))
        return (up["id"]==down["id"] and up["effect"]["delta"]>up["effect"]["margin"]>0 and
                math.isclose(up["effect"]["delta"],-down["effect"]["delta"],abs_tol=1e-6) and
                all(len(r["out"])==4 and all(s["iterations"]>=750 for s in r["out"]) for r in (up,down)))
    def tanks():
        rows=read("tank-direct-check")
        return ({(r["spec"],r["profile"]) for r in rows}=={(s,p) for s in (66,73,104,250,268,581)
                for p in ("melee","magic")} and all(r["hits"]>0 and
                max(abs(v) for v in r["difference"].values())<1e-6 for r in rows))
    def routes():
        return role_routes(read("tank-swaps"),read("tank-extra-swaps"),read("role-route-check"))
    def load():
        return all(verified_load(read(name),count,live) for name,count,live in [
            ("retail-burst-dev",16,True),("retail-burst20-dev",20,True),("queue-20",20,False)])
    def smoke():
        report=read("dev-smoke")
        expected={path:200 for path in ("/ru/wow/characters","/wow/characters","/ru/wow/forever/auction","/wow/forever/auction")}
        for path in ("/api/wow/gear-progress","/api/wow/gear-inventory?character=qa"):
            expected[path+" anonymous"]=401
            expected[path+" cross origin"]=403
        return (report["origin"]=="https://dev.wowarcana.com" and report["guestSaved"]==0 and
                report["status"]==expected and report["locations"]==31 and
                all(report[s]=="healthy" for s in ("web","api","forever-market","simulation","postgres","edge")) and
                report["foreverWorker"]==read("forever-mixed-dev")["revision"] and
                all(row["revision"]==report["foreverWorker"] for row in read("forever-nine-dev")))
    for name,fn in [("dungeons",dungeons),("dropEquipment",equipment),("dungeonCrosscheck",secondary),("additionalUI",additional),("raidRoster",roster),("raidDrops",raids),("nativePresets",native),
            ("nativeVectors",vectors),("nativeUI",native_ui),("nineClasses",nine),("winnerReplay",direct),("mixedReceipt",combined),("mixedResume",continuation),("publishedRates",rates),("rareBossUI",rare),("devSmoke",smoke),("foreverPositiveUI",media),
            ("foreverNoGainUI",ui),("tier",tier),("tankParity",tanks),("roleCoverage",lambda:role_parity(read("retail-role-audit"))),
            ("roleSwaps",lambda:role_swaps(read("retail-role-audit"),read("tank-swaps"))),("roleRoutes",routes),("queue",load),
            ("retailBrowser",retail_ui),("healerScenarioAccounting",healing),
            ("vaultExportWeek",lambda:vault_export_week(read("retail-vault-week"),read("retail-import-check"))),
            ("rankBoundaries",ranks),("importedControl",inventory)]:
        verify(name,fn)
    return dict(checks=checks,sha256=inputs,scope="Numerical and browser evidence only. Manual criteria remain separate.")


if __name__=="__main__":
    result=evaluate(Path(sys.argv[1]))
    print(json.dumps(result,indent=2))
    sys.exit(0 if all(value=="pass" for value in result["checks"].values()) else 1)
