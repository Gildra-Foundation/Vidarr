"""Read-only cross-edition evidence checks. Never deploy or authorize a release."""
import hashlib
import json
import math
from pathlib import Path
import sys

import gear_effect_audit as effects
import gear_hand_audit as hands
import gear_inventory_audit as inventory_audit
import gear_tank_alternatives as tank_alternatives
import gear_healing_audit as healing_audit
import verify_holy_priest as holy

CLASSES=set("druid hunter mage paladin priest rogue shaman warlock warrior".split())
RAIDS={"barrow-deeps","hyjal-summit","onyxias-lair"}
SCREENS={(lang,w) for lang in ("ru","en") for w in (390,1440)}


ROLE_ENGINE="SimulationCraft 1210-01 · 2353129"
ROLE_BUILD="12.1.7.71319"


def native_refusal(value):
    return isinstance(value,dict) and set(value)=={"unsupported"} and value["unsupported"] is True


def tank_parity(rows, service=None):
    attacks = {"magic":17, "melee":58}
    expected = {(spec, kind) for spec in (66,73,104,250,268,581) for kind in attacks}
    if len(rows) != len(expected) or {(r["spec"],r["profile"]) for r in rows} != expected:
        return False
    metrics = {"dtps","healing","absorption"}
    if service is not None:
        if not role_parity(service):
            return False
        readings = {(r["direct"]["spec"], r["tank"]["profile"]):r["tank"]
                    for r in service["rows"] if r["direct"]["control"].isdigit()}
    for row in rows:
        if row["hits"] != attacks[row["profile"]] or set(row["difference"]) != metrics:
            return False
        for key in metrics:
            value, error = row[key], row["difference"][key]
            if (type(value) not in (int,float) or not 0 <= value < math.inf or
                    type(error) not in (int,float) or not abs(error) < 1e-6):
                return False
            if service is not None:
                actual = value - readings[row["spec"],row["profile"]][key]
                if not math.isclose(actual,error,rel_tol=0,abs_tol=1e-12):
                    return False
    return True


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


def role_routes(swaps, extra, decisions, *, archived=False):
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
                                    eligible=archived and all(e["kind"] in {"lower","uncertain"} for e in encounters),encounters=encounters))
    if not archived:
        return decisions == expected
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
    index={"Neck":"1","Finger1":"10","Wrist":"5","Legs":"8","Back":"3","Waist":"7","Hands":"6"}
    swaps={index[c["slot"]]:c["item"] for c in winner["changes"]}
    return (replay["spec"]==run.get("spec","mage-fire") and replay["goal"]==goal and
            len(swaps)==len(winner["changes"]) and replay["changes"]==swaps and
            all(math.isclose(x,y,abs_tol=1e-8,rel_tol=0) for x,y in (
                (run["baselineDps"],replay["baseline"]),(winner["dps"],replay["dps"]),
                (winner["gain"],replay["gain"]),(winner["gainStandardError"],replay["standardError"]))))


def retail_browser(report):
    """Accept only a complete historical or current set on every screen."""
    cases = json.loads(Path(__file__).with_name("gear_browser_cases.json").read_text())
    stats = report["farmStats"]
    if any(stats[k] != 0 for k in ("flaky", "skipped", "unexpected")):
        return False
    if stats["expected"] != len(report["farm"]):
        return False
    expanded = stats["expected"] == 132
    for key in ("farm", "auction"):
        titles = cases[key] + (cases[key + "Added"] if expanded else [])
        expected = {(f"{lang}-{width}", title) for lang, width in SCREENS for title in titles}
        rows = report[key]
        if len(rows) != len(expected) or any(row["status"] != "passed" for row in rows):
            return False
        if {(row["project"], row["title"]) for row in rows} != expected:
            return False
    return True


def verified_load(data, count, live):
    rows=data["rows"]
    return (len(rows)==data["users"]==count and data["peak"]==2 and
            {r["index"] for r in rows}==set(range(count)) and any(r["refused"]>0 for r in rows) and
            all(r["starts"]==1 and r["status"]=="completed" and not r.get("error")
                and r["posts"]==r["refused"]+1 and 0<=r["waitMs"]<=r["endMs"]<=data["elapsedMs"] for r in rows)
            and (not live or (all(r["coverage"]["instancesChecked"]>0 for r in rows)
                             and sum(r["coverage"]["executions"] for r in rows)>0)))


def raid_guard(report,worker,engine,control):
    if (report["origin"]!="https://dev.wowarcana.com" or report["createdByRefusals"]!=0
            or len(report["raids"])!=3 or {s["id"] for s in report["raids"]}!=RAIDS
            or any(s["kind"]!="raid" or s["count"]!=0 or s["randomCount"]!=0 for s in report["raids"])):
        return False
    expected={(source,order) for source in ("loot","combined") for key in RAIDS
              for order in ((key,),(key,"scholomance"),("scholomance",key))}
    rows=report["refusals"]
    if (len(rows)!=len(expected) or {(r["source"],tuple(r["locations"])) for r in rows}!=expected
            or any(r["status"]!=400 or r["reason"]!="Select verified Forever locations" for r in rows)):
        return False
    good=report["controls"]
    return (len(good)==2 and good[0]["source"]=="loot" and good[0]|{"source":"combined"}==good[1]
            and good[0]["revision"]==worker and good[0]["engineRevision"]==engine
            and good[0]["slots"]==[5] and good[0]["locations"]==["scholomance"]
            and good[0]["domainExhausted"] is True and good[0]["mode"]=="full" and good[0]["budgetCopper"]==0
            and all(control[k]==v for k,v in good[0].items())
            and confirmed(good[0]["bestDps"],good[0]["baselineDps"],0))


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
    slots=("Head","Neck","Shoulder","Back","Chest","Wrist","Hands","Waist","Legs","Feet",
           "Finger1","Finger2","Trinket1","Trinket2","MainHand","OffHand","Ranged")
    selected=run.get("slots",[])
    changes=[c.get("slot") for c in winner["changes"]]
    return (run["source"]=="loot" and run["engine"]=="WoWSims Forever" and run["domainExhausted"] is True
            and run.get("mode")=="full" and run.get("budgetCopper")==0 and run.get("foreignGuestHTTP")==404
            and all(type(i) is int and 0<=i<len(slots) for i in selected) and len(selected)==len(set(selected))
            and len(changes)==len(set(changes)) and set(changes)<={slots[i] for i in selected}
            and winner["purchases"]==winner["lots"]==[]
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


def roll_catalog(data, audit, replay, icons):
    from collections import Counter, defaultdict
    if not (data["edition"]=="forever" and data["catalog"]==audit["catalog"]==replay["catalog"]
            and replay["iterations"]>=2 and len(data["excluded"])==30):
        return False
    expected=defaultdict(set)
    unresolved=Counter((r["slug"],r["id"]) for r in audit["excluded"] if r["reason"]=="unresolvedSuffix")
    for r in data["excluded"]:
        if r["reason"]!="bossOrZone":
            return False
        unresolved[(r["slug"],r["id"])]-=1
    for slug,rows in data["sources"].items():
        if slug not in audit["locations"] or slug in RAIDS:
            return False
        for row in rows:
            unresolved[(slug,row["id"])]-=1
            if (not row["boss"] or not row["npcId"] or not row["suffixes"] or
                    sorted(set(row["suffixes"]))!=row["suffixes"]):
                return False
            for suffix in row["suffixes"]:
                if type(suffix)!=int or not 1<=suffix<65536:
                    return False
                expected[(row["id"],suffix)].add((slug,row["npcId"]))
    if (any(unresolved.values()) or len(expected)!=1182 or sum(map(len,expected.values()))!=1217 or
        len(icons)!=40 or {r["id"] for r in icons}!={key[0] for key in expected} or
        not all(min(r["width"],r["height"])>=32 and len(r["sha256"])==64 and
                r["path"].startswith("/images/wow/forever/icons/") for r in icons)):
        return False
    for r in replay["rows"]:
        routes=expected.pop((r["id"],r["suffix"]),None)
        if not routes or sorted(routes)!=sorted(map(tuple,r["routes"])) or len(r["sampleHash"])!=64:
            return False
    return (not expected and Counter(r["profile"] for r in replay["rows"])==replay["profiles"]
            and {k.split("-")[0] for k in replay["profiles"]}==CLASSES)


def roll_domain(doc, options, engine):
    if (doc["engine"]!=engine or doc["item"]!=11118 or doc["samples"]!=750 or doc["seed"]!=3241701 or
        doc["otherRing"]!=22339 or len(doc["rows"])!=len(options) or len(options)!=35 or
        {r["suffix"] for r in doc["rows"]}!=set(options)):
        return False
    for r in doc["rows"]:
        if not (math.isfinite(r["dps"]) and r["dps"]>0 and math.isfinite(r["error"]) and r["error"]>=0 and
                math.isclose(r["dps"]-doc["baseline"],r["gain"],rel_tol=0,abs_tol=1e-8) and
                r["confirmed"] is (r["gain"]>1.96*r["error"])):
            return False
    confirmed_rows=[r for r in doc["rows"] if r["confirmed"]]
    return bool(confirmed_rows) and min(confirmed_rows,key=lambda r:(-r["dps"],r["suffix"]))["suffix"]==doc["winner"]


def bank_control(fmt,run,proof,engine,release):
    # This gate validates the controlled export and search only. It cannot certify an in-game bank.
    digest=hashlib.sha256((json.dumps(fmt,indent=2,ensure_ascii=False)+"\n").encode()).hexdigest()
    if digest!="2879ada7378f555eade67d291d26aae4e1cf4a5b62d985b179b9fa981cdc3613":
        return False
    views=run["rows"]
    winner=run["bestDps"]
    refusals={"name","confirmed","edition","duplicate","account","missing","enchant"}
    if not (fmt["personalExport"] is False and fmt["controlledClient"] is True and run["bankImport"] is True
            and run["manualBags"] is False and run["inventoryCount"]==4 and run["inventorySkipped"]==0
            and run["revision"]==release and run["engineRevision"]==engine and run["slots"]==[10,11]
            and run["locations"]==["uldaman"] and run["mode"]=="full" and run["domainExhausted"] is True
            and run["visited"]==int(run["domainSize"])==16 and run["scored"]==12
            and run["simulationFights"]==5250 and proof["distinct"]==7 and proof["samples"]==750
            and proof["mirrorsEqual"] is True and run["foreign"]==404 and run["rejected"]==dict.fromkeys(refusals,400)
            and len(views)==4 and {(v["lang"],v["width"]) for v in views}==SCREENS
            and all(v["overflow"]==0 and v["errors"]==[] and v["finished"] is True for v in views)
            and confirmed(winner,run["baselineDps"],0) and not winner["lots"] and len(winner["changes"])==2):
        return False
    copies=[{},{"id":19147},{"id":11118,"randomSuffix":13089},{"id":11118,"randomSuffix":13093}]
    domain=[[a,b] for a in copies for b in copies if not a.get("id")==b.get("id")==11118]
    rows=proof["rows"]
    if [r["rings"] for r in rows]!=domain:
        return False
    actual=[{},{}]
    for change in winner["changes"]:
        if change["oldItem"] or change["acquisition"]!="owned" or change.get("sources"):
            return False
        actual[("Finger1","Finger2").index(change["slot"])]=change["item"]
    if actual!=[{"id":19147}]*2:
        return False
    pick=rows[domain.index(actual)]
    for row in rows:
        twin=rows[domain.index(row["rings"][::-1])]
        if (row["error"]<0 or not math.isclose(row["dps"]-proof["baseline"],row["gain"],abs_tol=1e-8)
                or any(row[k]!=twin[k] for k in ("gain","error","dps"))):
            return False
    return (pick["dps"]==max(row["dps"] for row in rows)
            and all(math.isclose(a,b,abs_tol=1e-8,rel_tol=0) for a,b in (
                (run["baselineDps"],proof["baseline"]),(winner["dps"],pick["dps"]),
                (winner["gain"],pick["gain"]),(winner["gainStandardError"],pick["error"]))))


def bag_copies(controls,proof,smoke,engine):
    ring={"id":19147}
    rolls=[{"id":11118,"random_suffix":s} for s in (13089,13093)]
    if [r["items"] for r in controls]!=[[ring],[ring,ring],rolls] or len(proof)!=3:
        return False
    for i,(job,replay) in enumerate(zip(controls,proof)):
        w=job["bestDps"]
        options=[{},ring] if i<2 else [{},{"id":11118,"randomSuffix":13089},{"id":11118,"randomSuffix":13093}]
        domain=[[a,b] for a in options for b in options if i==1 or not (a and b)]
        rows=replay["rows"]
        if not (job["revision"]==smoke["foreverWorker"] and job["engineRevision"]==engine
                and job["source"]=="loot" and job["mode"]=="full" and job["locations"]==["uldaman"]
                and job["slots"]==[10,11] and job["randomProperties"] is False and job["manualBags"] is True
                and job["inventorySkipped"]==0 and job["inventoryCount"]==len(job["items"])
                and job["domainExhausted"] is True and job["visited"]==int(job["domainSize"])==len(options)**2
                and job["scored"]==len(domain) and job["simulationFights"]==750*replay["distinct"]
                and replay["distinct"]==(2 if i==0 else 3) and replay["mirrorsEqual"] is True
                and replay["samples"]==750 and [r["rings"] for r in rows]==domain
                and confirmed(w,job["baselineDps"],0) and not w["lots"] and len(w["changes"])==(2 if i==1 else 1)):
            return False
        actual=[{},{}]
        for c in w["changes"]:
            idx=("Finger1","Finger2").index(c["slot"])
            if actual[idx] or c["oldItem"] or c["acquisition"]!="owned" or c.get("sources"):
                return False
            actual[idx]=c["item"]
        if actual!=replay["chosen"] or actual not in domain:
            return False
        for row in rows:
            if not (row["dps"]>0 and math.isfinite(row["error"]) and row["error"]>=0 and
                    math.isclose(row["dps"]-job["baselineDps"],row["gain"],rel_tol=0,abs_tol=1e-8)):
                return False
        for row in rows:
            mirror=rows[domain.index(row["rings"][::-1])]
            if any(row[k]!=mirror[k] for k in ("gain","dps","error")):
                return False
        selected=rows[domain.index(actual)]
        if not (selected["dps"]==max(r["dps"] for r in rows) and
                all(math.isclose(x,y,rel_tol=0,abs_tol=1e-8) for x,y in (
                    (selected["dps"],w["dps"]),(selected["gain"],w["gain"]),(selected["error"],w["gainStandardError"])))):
            return False
    return (len({j["baselineDps"] for j in controls})==1 and
            controls[1]["bestDps"]["gain"]>controls[0]["bestDps"]["gain"])


def bag_proof(fmt,run,views,smoke,domain):
    # This proves interoperability on the controlled links only. It cannot
    # attest to an account, a live personal export or actual bank contents.
    expected=[dict(id=11118,enchant=0,random_suffix=x) for x in (13093,13089)]
    expected.extend([dict(id=18397),dict(id=18397,enchant=0,random_suffix=0)])
    if not (fmt["exporter"]=="v3.2.22" and fmt["personalExport"] is False and fmt["controlledContainers"] is True
            and fmt["export"]=={"items":expected}
            and hashlib.sha256(json.dumps(fmt["modules"],sort_keys=True).encode()).hexdigest()==
                "e52f4749f203ae92ab90a7796c47b1eeb3f301b2acbaea5a27df270fdfee8d6a"
            and run["revision"]==smoke["foreverWorker"] and run["engineRevision"]==domain["engine"]
            and run["manualBags"] is True and run["inventoryCount"]==4 and run["inventorySkipped"]==0
            and run["resetOnEdit"] is True and run["resetOnUpload"] is True and run["foreign"]==404
            and run["rejected"]==dict(name=400,confirmed=400,edition=400,export=400)
            and run["source"]=="loot" and run["mode"]=="full" and run["locations"]==["uldaman"]
            and run["slots"]==[10] and run["randomProperties"] is False and run["domainExhausted"] is True
            and run["visited"]==int(run["domainSize"])==4 and run["scored"]==3
            and run["simulationFights"]==2250 and domain["samples"]==750 and domain["otherRing"]==22339):
        return False
    winner=run["bestDps"]
    change,=winner["changes"]
    choices=[r for r in domain["rows"] if r["suffix"] in {13089,13093}]
    if len(choices)!=2 or {r["suffix"] for r in choices}!={13089,13093}:
        return False
    best=max(choices,key=lambda r:r["dps"])
    return (best["confirmed"] is True and change["item"]==dict(id=11118,randomSuffix=best["suffix"])
            and change["slot"]=="Finger1" and change["oldItem"]=={} and change["acquisition"]=="owned"
            and not change.get("sources") and not winner["lots"] and confirmed(winner,run["baselineDps"],0)
            and run["baselineDps"]==domain["baseline"]
            and all(math.isclose(x,y,abs_tol=1e-8,rel_tol=0) for x,y in (
                (winner["dps"],best["dps"]),(winner["gain"],best["gain"]),(winner["gainStandardError"],best["error"])))
            and len(views)==4 and {(r["lang"],r["width"]) for r in views}==SCREENS
            and all(r["roll"]==best["suffix"] and r["overflow"]==0 and r["errors"]==[] and
                    all(r[k] is True for k in ("manual","noBank","noFarming","icon","tooltip")) for r in views))


def conditional_winner(run, control, views, table, smoke, domain):
    winner=run["bestDps"]
    change,=winner["changes"]
    src,=change["sources"]
    suffix=change["item"]["randomSuffix"]
    ring,=[r for r in table["sources"]["uldaman"] if r["id"]==11118]
    if not roll_domain(domain,ring["suffixes"],run["engineRevision"]):
        return False
    option,=[r for r in domain["rows"] if r["suffix"]==suffix]
    if not (run["mode"]=="full" and run["domainExhausted"] and int(run["domainSize"])==run["visited"]==37 and
            run["scored"]==36 and suffix==domain["winner"] and domain["baseline"]==control["baseline"] and
            all(math.isclose(option[k],control[k],rel_tol=0,abs_tol=1e-8) for k in ("gain","error","dps")) and
            run["revision"]==smoke["foreverWorker"] and run["engineRevision"]==control["engine"]
            and run["source"]=="loot" and run["slots"]==[10] and run["locations"]==["uldaman"]
            and run["randomProperties"] is True and run["observedRates"]=={} and native_refusal(run["native"])
            and change["slot"]=="Finger1" and change["oldItem"]=={} and change["acquisition"]=="loot"
            and change["item"]==control["item"]==dict(id=11118,randomSuffix=suffix)
            and src["randomSuffix"]==suffix and src["location"]=="uldaman"
            and any(row["id"]==11118 and row["npcId"]==src["npcId"] and suffix in row["suffixes"]
                    for row in table["sources"]["uldaman"])
            and control["directMatchesInjected"] is True and control["availableByDefault"] is False
            and control["samples"]==750 and confirmed(winner,run["baselineDps"],0)
            and all(math.isclose(x,y,abs_tol=1e-8,rel_tol=0) for x,y in (
                (control["baseline"],run["baselineDps"]),(control["dps"],winner["dps"]),
                (control["gain"],winner["gain"]),(control["error"],winner["gainStandardError"])))):
        return False
    return (len(views)==4 and {(r["lang"],r["width"]) for r in views}==SCREENS and
            all(r["roll"]==suffix and r["overflow"]==0 and not r["errors"] and
                all(r[k] is True for k in ("icon","tooltip","journal","conditional","noRate")) for r in views))


def healing_outcome(trials):
    # Reconstruct the comparison from unhealed damage rather than reported HPS.
    if len(trials)!=2:
        return "unknown"
    changes=[]
    for targets,seconds,damage in [(1,30,480000),(5,180,3960000)]:
        trial=next((x for x in trials if x["base"]["targets"]==targets),None)
        if trial is None:
            return "unknown"
        base,swap=trial["base"],trial["swap"]
        for t in (base,swap):
            if (t["targets"]!=targets or t["seconds"]!=seconds or t["incoming"]!=damage or
                not 0<=t["mana"]<=100 or not 0<=t["deficit"]<=damage or
                not all(math.isfinite(t[k]) and t[k]>=0 for k in ("healed","absorbed","hps")) or
                abs(t["healed"]+t["absorbed"]+t["deficit"]-damage)>1e-6 or
                abs(t["hps"]-(damage-t["deficit"])/seconds)>1e-6):
                return "unknown"
        changes.append((base["deficit"]-swap["deficit"])/seconds)
    single,party=changes
    if single < -1e-6:
        return "both" if party < -1e-6 else "single"
    if party < -1e-6:
        return "party"
    return "gain" if max(changes)>1e-6 else "flat"


def current_healer_routes(models, proof, conditions, echo):
    if proof.get("version") != 2 or proof["counts"] != dict(baseline=55, listed=30):
        return False
    rows = []
    profiles = {p["spec"]: p["rows"] for p in conditions["profiles"]}
    profiles[257] = echo["rows"]
    if len(models) != 7 or {p["spec"] for p in models} != set(profiles):
        return False
    for profile in models:
        spec = profile["spec"]
        groups = {}
        for original, measured in zip(profile["measured"], profiles[spec], strict=True):
            ident, slot = original["itemId"], original["slotType"]
            gain = original["roleGain"]
            new = measured if spec == 257 else measured["roleGain"]
            keys = ("item", "old", "slot") if spec == 257 else ("itemId", "currentItemId", "slotType")
            if [measured[k] for k in keys] != [ident, original["currentItemId"], slot]:
                return False
            if (new["change"] if spec == 257 else new["mastery"]) != gain["mastery"]:
                return False
            if any(new["model"][k] != gain["model"][k] for k in ("before", "after", "percent", "spell")):
                return False
            decision = measured["decision"]
            listed = decision["eligible"]
            row = dict(spec=spec, itemId=ident, slotType=slot, listed=listed, decision=decision)
            groups.setdefault(slot, []).append((row, new["model"]["percent"], gain["gain"]))
            rows.append(row)
        for group in groups.values():
            first = min(group, key=lambda x: (not x[0]["listed"], -x[1], -x[2], x[0]["itemId"]))[0]
            for row, _, _ in group:
                row["firstInSlot"] = first["itemId"]
    if (len(rows) != 72 or rows != proof["rows"] or sum(r["listed"] for r in rows) != 30 or
            sum(r["decision"]["baseline"] == "gain" for r in rows) != 55):
        return False
    return all(r["listed"] is r["decision"]["eligible"] and type(r["listed"]) is bool for r in proof["rows"])


def healer_routes(models,proof):
    from collections import Counter
    expected=dict(gain=59,both=4,single=6,party=3,flat=0,unknown=0)
    if proof["counts"]!=expected or len(proof["rows"])!=72:
        return False
    rows=[]
    for model in models:
        grouped={}
        for t in model["measured"]:
            m=t["roleGain"]["model"]
            status=healing_outcome(m["trials"])
            if not math.isfinite(m["percent"]) or m["percent"]<=0.001:
                return False
            row=dict(spec=model["spec"],itemId=t["itemId"],slotType=t["slotType"],listed=status=="gain",reason=status)
            rows.append(row)
            grouped.setdefault(t["slotType"],[]).append((row,m["percent"],t["roleGain"]["gain"]))
        for group in grouped.values():
            first=min(group,key=lambda v:(not v[0]["listed"],-v[1],-v[2],v[0]["itemId"]))[0]
            for row,_,_ in group:
                row["firstInSlot"]=first["itemId"]
    return rows==proof["rows"] and Counter(r["reason"] for r in rows)==Counter(expected)


def npc_quotes(fmt, live, ring, trinket, baseline):
    # These are proctored inputs. A successful replay cannot stand in for
    # a receipt from an actual player interacting with a merchant.
    if (fmt["personalReceipt"] is not False or fmt["controlledCosts"] is not True or
        fmt["addonSHA256"]!="6d15ee0b2d4fe7ee1ade0e080d9612b284c89e269c1db08407c5e49d846709d7" or
        fmt["uiSHA256"]!="386fb0e9dd8347ab6e5e414fd6a9ba029f19391618092a2e2df0abf728b0c337" or
        fmt["cases"]!=[dict(comment=f"# upgrade_levels=5:3:c#3445#{n}#{int(n<20)}:/6:6:c#3445#20#0:",
                            totals=[n,n+20]) for n in (0,10,20)]):
        return False
    if not inventory_rank_proof(baseline) or any(
        (r["build"],r["hash"],r.get("week")) != (baseline["build"],baseline["hash"],baseline["week"])
        for r in (live,ring,trinket)):
        return False
    remaining={(1,30,0,"inventory"),(1,29,321,"inventory"),(0,0,0,"inventory"),
               (2,19,321,"inventory"),(1,30,0,"personal-vault")}
    for row in live["rows"]:
        key=row["idx"],row["hero"],row["mark"],row["source"]
        if key not in remaining or row["engine"]!="SimulationCraft 1210-01 · 18428cd" or row["account"]!=321:
            return False
        remaining.remove(key)
        quoted=row["source"]=="inventory"
        totals=fmt["cases"][row["idx"]]["totals"] if quoted else [20,40]
        expected=[baseline["directImports"][0]]
        for i,cost in enumerate(totals,1):
            if cost<=row["hero"]:
                upgrade={"from":315,"rank":4+i,"cost":cost,"crest":"hero"}
                if quoted:
                    upgrade.update(npc=True)
                if cost<20*i:
                    upgrade.update(baseCost=20*i)
                expected.append(baseline["directImports"][i]|dict(upgrade=upgrade,cost=cost))
        best=expected[-1]
        if (row["targets"]!=expected or row["winner"]!=dict(route=[row["source"]],items=1,
            level=best["level"],cost=best["cost"],deltaDps=best["deltaDps"],copper=0)):
            return False
    for report,slot,item,base,rank in [(ring,"FINGER",159459,318,1),(trinket,"TRINKET",270175,328,4)]:
        if len(report["rows"])!=1:
            return False
        row=report["rows"][0]
        if (row["slots"]!=[slot+"_2",slot+"_1"] or row["base"]!=base or len(row["targets"])!=2 or
            row["quote"]!="# upgrade_levels="+"/".join(
                f"{n}:{level-base}:c#3446#"+("10#1:" if n==rank+1 else "20#0:")
                for n,level in enumerate([318,321,324,328,331,334],1) if n>rank)):
            return False
        for i,t in enumerate(row["targets"],1):
            if (t["slot"]!=slot+"_2" or t["itemId"]!=item or t["level"]!=base+i*3 or
                t["verification"]!="variant_verified" or "deltaDps" in t or
                t["upgrade"]!={"from":base,"crest":"myth","cost":20*i-10,"npc":True,"rank":rank+i,"baseCost":20*i} or
                t["bonusIds"]!=([12849+i,6652,13668] if slot=="FINGER" else [6652,13334,12852+i])):
                return False
            if slot=="TRINKET" and (t.get("tank") or t.get("roleGain")):
                return False
    trials=ring["rows"][0]["targets"][1]["tank"]
    # The 1092 archive predates five-seed mixed attacks. It cannot certify the current run.
    samples = ({"melee":99,"magic":99} if baseline["hash"] == LEGACY_RANK_HASH
               else {"melee":749,"magic":749,"mixed":3745})
    if remaining or len(trials)!=len(samples) or {t["before"]["profile"] for t in trials}!=set(samples):
        return False
    for trial in trials:
        profile = trial["before"]["profile"]
        if trial["engine"] != ROLE_ENGINE or trial["after"]["profile"] != profile:
            return False
        for reading in (trial["before"],trial["after"]):
            if (reading["samples"] != samples[profile] or type(reading["deaths"]) is not int
                    or not 0 <= reading["deaths"] <= reading["samples"]
                    or not all(type(reading[field]) in (int,float) and math.isfinite(reading[field])
                               and reading[field] >= 0
                               for field in ("dtps","dtpsStandardError","healing","absorption"))):
                return False
    return True


# Captured EU controls. Do not mix the costs of one period with another period's inventory.
LEGACY_RANK_HASH = "95deb5af9a79cd96ee26665d2b81cc151d8ce1a5b54a67f525318c1ae6e38e61"
RANK_SNAPSHOTS = {
    LEGACY_RANK_HASH:
        (1796184000000, "2026-12-09T04:00:00.000Z"),
    "1ce5ffa6eabe07d391c72191f332e3fbd70c9a1d8185e9b62ff60e725b28f6d4":
        (1796788800000, "2026-12-16T04:00:00.000Z"),
}


def inventory_rank_proof(report):
    week = report.get("week", {})
    if (report["build"] != "12.1.7.71319" or
            RANK_SNAPSHOTS.get(report["hash"]) != (week.get("startAt"), week.get("resetAt"))):
        return False
    # Pinned results with each rank also imported directly, without upgrade credit.
    dps=[4394.771305484959,4612.695401208242,4798.683472913137]
    margins=[1.418374643893084,1.4196475122553427,1.4206581376155831]
    budgets={(40,0):[0,20,40],(19,0):[0],(20,318):[0,0,20]}
    direct=report["directImports"]
    if len(direct)!=3:
        return False
    remaining={(s,h,m) for s in ("inventory","personal-vault") for h,m in budgets}
    for r in report["rows"]:
        key=r["source"],r["hero"],r["mark"]
        if key not in remaining or r["account"]!=321 or r["engine"]!="SimulationCraft 1210-01 · 18428cd":
            return False
        remaining.remove(key)
        costs=budgets[key[1:]]
        if len(r["targets"])!=len(costs):
            return False
        for i,(t,cost) in enumerate(zip(r["targets"],costs)):
            upgrade=dict(crest="hero",cost=cost,rank=4+i,**{"from":315}) if i else None
            if i and cost<i*20:
                upgrade.update(baseCost=i*20,watermark=318)
            if direct[i]!={k:v for k,v in t.items() if k not in ("cost","upgrade")}|{"cost":0}:
                return False
            if (t["slot"]!="HANDS" or t["id"]!=159337 or t["level"]!=315+3*i or
                t["bonusIds"]!=[12844+i] or t["modifiers"]!=[dict(type=9,value=90)] or
                t["cost"]!=cost or t.get("upgrade")!=upgrade or t["verification"]!="simulated" or
                t["deltaDps"]!=dps[i] or t["marginPercent"]!=margins[i]):
                return False
        last=len(costs)-1
        if r["winner"]!=dict(route=[r["source"]],items=1,level=315+3*last,cost=costs[last],deltaDps=dps[last],copper=0):
            return False
    return not remaining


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


def vault_rollover(periods, previous, current, repeated, control):
    """Match the same export minute across adjacent public EU periods."""
    from datetime import datetime
    def millis(value):
        return int(datetime.fromisoformat(value.replace("Z","+00:00")).timestamp()*1000)
    if (periods["base"] != "https://eu.api.blizzard.com/data/wow/mythic-keystone/period/"
            or len(periods["periods"]) != 2 or len(repeated["rows"]) != 1):
        return False
    new, old = periods["periods"]
    if (new["id"] <= old["id"] or new["start"] != old["end"] + 1000 or
            not new["start"] <= millis(periods["retrieved"]) <= new["end"]):
        return False
    for period, report in ((old,previous),(new,current)):
        if (report["week"]["startAt"] != period["start"]
                or millis(report["week"]["resetAt"]) != period["end"] + 1000
                or not vault_export_week(report, control)):
            return False
    retry = repeated["rows"][0]
    return (repeated["week"] == current["week"] and retry["name"] == "prior"
            and retry["exportedAt"] == previous["rows"][2]["exportedAt"]
            and new["start"] <= retry["importedAt"] <= new["end"]
            and retry["rejected"] == "vault_week_unverified"
            and set(retry) == {"name","exportedAt","importedAt","rejected"})


def live_artifacts(art,table,rolls,previous):
    from re import fullmatch
    paths=art["files"]
    mapping={r["id"]:r["path"] for r in art["rows"]}
    ids={r["id"] for z in table["sources"].values() for r in z["drops"]}|{r["id"] for r in rolls}
    if not (art["origin"]=="https://dev.wowarcana.com" and art["catalog"]==table["catalog"]
            and len(mapping)==len(art["rows"]) and set(mapping)==ids and set(paths)==set(mapping.values())):
        return False
    for path,record in paths.items():
        if not (fullmatch(r"/images/wow/forever/icons/(?:[0-9]+[.]webp|item-[0-9]+[.]jpg)",path)
                and record["status"]==200 and record["contentType"]==("image/webp" if path.endswith(".webp") else "image/jpeg")
                and min(record["width"],record["height"])>=32 and fullmatch("[0-9a-f]{64}",record["sha256"])):
            return False
    return (all(mapping[r["id"]]==r["path"] and paths[r["path"]]["sha256"]==r["sha256"] for r in rolls)
            and all(paths[r["path"]]["sha256"]==r["sha256"] for r in previous["files"]))


def missing_rates(proof,loot,book,loot_hash,rate_hash):
    from re import fullmatch
    gaps={(slug,r["npcId"],r["id"]):r for slug,zone in loot["sources"].items() if slug not in RAIDS
          for r in zone["drops"] if f'{r["npcId"]}/{r["id"]}' not in book[slug]["samples"]}
    pages=proof["rows"]
    if not (proof["loot"]==loot_hash and proof["rates"]==rate_hash and len(pages)==len(gaps)==104
            and len({r["id"] for r in pages})==82 and {(r["slug"],r["npcId"],r["id"]) for r in pages}==set(gaps)):
        return False
    pinned={(6906,9400):[315,766],(6906,9401):[371,766],(10440,13505):[2,1977]}
    recorder={(642,1937):[3,3],(263886,274612):[2,3],(263886,274615):[1,3],
              (260243,274609):[2,4],(260243,274610):[2,4]}
    for r in pages:
        pair=r["npcId"],r["id"]
        drop=gaps[r["slug"],*pair]
        expected=({"neverff":pinned[pair]} if pair in pinned else
                  {"recorder":recorder[pair]} if pair in recorder else {})
        if not (r["samples"]==expected and r["boss"]==drop["boss"] and r["friendly"]==drop.get("friendly",[])
                and fullmatch("https://azeroth[.]wiki/forever/items/[a-z0-9-]+",r["url"])
                and fullmatch("[0-9a-f]{64}",r["sha256"])):
            return False
    return True


def count_controls(counts,review,before,after,proof,engine,release):
    expected={}
    for row in review["rows"]:
        if "neverff" in row["samples"]:
            seen,kills=row["samples"]["neverff"]
            expected.setdefault(row["slug"],{})[f'{row["npcId"]}/{row["id"]}']=dict(seen=seen,kills=kills,href=row["url"])
    if not (counts==expected and sum(map(len,counts.values()))==3 and len(before)==len(after)==len(proof)==2):
        return False
    for old,run,replay,race in zip(before,after,proof,("RaceOrc","RaceHuman"),strict=True):
        horde=race=="RaceOrc"
        winner=run["bestDps"]
        seen=counts["uldaman"]["6906/9401"]
        rates={"uldaman":dict(source="uldaman",samples={},counts={"6906/9401":seen})} if horde else {}
        views=run["views"]
        if not (old["observedRates"]=={} and run["observedRates"]==rates
                and old["revision"]=="99fe2b5fbcdf78b0422d57598ac842fac329df26"
                and run==old|dict(revision=release,observedRates=rates,views=views) and run["race"]==replay["race"]==race
                and run["engineRevision"]==engine and run["revision"]==release and run["mode"]=="full"
                and run["domainExhausted"] is True and run["locations"]==["uldaman"] and run["slots"]==[15]
                and int(run["domainSize"])==run["visited"]==(3 if horde else 2) and run["scored"]==(2 if horde else 1)
                and run["simulationFights"]==750*run["scored"] and replay["iterations"]==750 and replay["slot"]==15
                and replay["faction"]==(2 if horde else 1) and replay["allowed"]==([9401] if horde else [])
                and winner["copper"]==0 and not winner["lots"] and not winner["purchases"]
                and len(views)==4 and {(v["lang"],v["width"]) for v in views}==SCREENS
                and all(math.isclose(a,b,abs_tol=1e-8,rel_tol=0) for a,b in (
                    (winner["gain"],replay["gain"]),(winner["gainStandardError"],replay["error"]),
                    (winner["dps"],replay["dps"]),(run["baselineDps"],replay["baseline"])))):
            return False
        if horde:
            change,=winner["changes"]
            route,=change["sources"]
            if not (change["slot"]=="OffHand" and change["oldItem"]=={} and change["item"]=={"id":9401}
                    and change["acquisition"]=="loot" and route["npcId"]==6906 and route["location"]=="uldaman"
                    and route["evidence"]==seen["href"] and confirmed(winner,run["baselineDps"],0)):
                return False
        elif winner["changes"] or winner["gain"]!=0 or winner["dps"]!=run["baselineDps"]:
            return False
        for v in views:
            if v["errors"]!=[] or v["overflow"]!=0:
                return False
            ru=v["lang"]=="ru"
            expected_view=(("48,43%","Выпадения 371 / 766","95%-й доверительный интервал · 44,911–51,971%",51.6)
                           if ru else ("48.43%","Drops 371 / 766","95% confidence interval · 44.911–51.971%",51.6))
            if (v["percent"],v["raw"],v["interval"],v["minutes"])!=(expected_view if horde else (None,)*4):
                return False
    return True


def restored_domain(job,trial,engine,release,spec,old,slot,slug,expected,visited):
    rows=trial["rows"]
    w=job["bestDps"]
    if not (job["spec"]==trial["spec"]==spec and job["mode"]=="full" and job["domainExhausted"] is True
            and job["locations"]==[slug] and trial["zone"]==slug and job["slots"]==[slot] and trial["slot"]==slot
            and job["engineRevision"]==engine and job["revision"]==release and int(job["domainSize"])==job["visited"]==visited
            and job["scored"]==len(rows)==len(expected) and {r["id"] for r in rows}==expected
            and trial["samples"]==750 and job["simulationFights"]==len(rows)*750
            and confirmed(w,job["baselineDps"],0) and not w["lots"]):
        return False
    for r in rows:
        if not (math.isfinite(r["dps"]) and r["dps"]>0 and math.isfinite(r["error"]) and r["error"]>=0 and
                math.isclose(r["dps"]-job["baselineDps"],r["gain"],rel_tol=0,abs_tol=1e-8)):
            return False
        if r["id"]==old and (r["gain"] or r["error"]):
            return False
    best=max((r for r in rows if r["gain"]>1.96*r["error"]),key=lambda r:r["dps"])
    swap,=w["changes"]
    src,=swap["sources"]
    return (src["location"]==slug and swap["slot"]==("Neck" if slot==1 else "MainHand")
            and swap["oldItem"]=={"id":old} and swap["item"]=={"id":best["id"]} and swap["acquisition"]=="loot"
            and all(math.isclose(a,b,abs_tol=1e-8,rel_tol=0) for a,b in (
                (w["dps"],best["dps"]),(w["gain"],best["gain"]),(w["gainStandardError"],best["error"]))))


def restored_drops(names,loot,secondary,book,engine,release,jobs,trials,views,replays):
    from re import fullmatch
    if not (len(names)==len(jobs)==len(trials)==len(views)==len(replays)==2 and
            {r["id"] for r in names}=={12709,22403}):
        return False
    for index,(ident,npc,slug,title,icon,sample) in enumerate((
            (22403,10997,"stratholme","Nacreous Shell Necklace",133297,[17.9,2173,4]),
            (12709,10430,"blackrock-spire","Pip's Skinner",135343,[19.3,3468,12]))):
        evidence,=[r for r in names if r["id"]==ident]
        cross=secondary["locations"][slug]
        drop,=[d for d in loot["sources"][slug]["drops"] if d["id"]==ident]
        view=views[index]
        screens=view["views"]
        if not (evidence["slug"]==slug and evidence["name"]==view["name"]==title and evidence["previousName"]!=title
                and evidence["npcId"]==drop["npcId"]==npc and evidence["boss"]==drop["boss"]
                and evidence["url"]==drop["evidence"] and fullmatch("[0-9a-f]{64}",evidence["sha256"])
                and evidence["playfulls"]==cross["source"] and evidence["bossTableSHA256"]==cross["sha256"]
                and book[slug]["samples"][f"{npc}/{ident}"]==sample and view["item"]==jobs[index]["restored"]==ident
                and len(screens)==4 and {(r["lang"],r["width"]) for r in screens}==SCREENS
                and all(r["tooltip"] is True and r["icon"]==icon and r["overflow"]==0 and r["errors"]==[] for r in screens)):
            return False
        swap,=view["bestDps"]["changes"]
        if index==0:
            if (swap["item"]!={"id":ident} or swap["sources"][0]["npcId"]!=npc or
                    swap["sources"][0]["evidence"]!=drop["evidence"] or
                    view["observedRates"][slug]["samples"]!={f"{npc}/{ident}":sample}):
                return False
        elif swap["oldItem"]!={"id":ident}:
            return False
        for ui,job,proof in ((False,jobs[index],trials[index]),(True,view,replays[index])):
            if index==0:
                spec,old,slot,domain=("druid-balance" if ui else "mage-fire"),6723,1,{12103,18723,18728,22403}
            else:
                spec,old,slot,domain="rogue-combat",(12709 if ui else 14151),14,{12582,12590,12709,12940,13183}
            if not restored_domain(job,proof,engine,release,spec,old,slot,slug,domain|{old},len(domain|{old})+index):
                return False
    return True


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
            and sum(totals.values())==1754 and totals["existing"]==761 and totals["alreadyReviewed"]==84)


def set_catalog(membership, definitions_hash, membership_hash):
    # The reviewed export includes both three-piece Highlander sets.
    return (membership["sets"]==definitions_hash=="c7da55c9fef87cad48f2ecfd97bce7ad184cd5ad9a14d54a754197e4b854c7fb" and
            membership_hash=="3f98527c0bdf1811c5b40e646f29d22486b58e0d37e05a00b0e07f7f636d76c1")


def isolated_member(row, membership, definitions):
    ident=row["id"]
    groups=[key for key,ids in membership["members"].items() if ident in ids]
    if not groups:
        return "isolatedSet" not in row and "equipment" not in row
    if groups!=[str(row.get("isolatedSet"))]:
        return False
    key=groups[0]
    gear=row["equipment"]
    return (min(definitions["sets"][key]["modeledCounts"]+definitions["sets"][key].get("unsupportedCounts",[]))>=2 and
            gear==membership["presets"][row["spec"]]|{row["slot"]:ident} and
            [i for i in gear.values() if i in membership["members"][key]]==[ident])


def native_vectors(table, report, revision, loot_hash, membership, definitions):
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
            len(rows)==len(checked)==485 and len(expected)==928 and
            membership["engine"]==revision and membership["catalog"]==table["catalog"] and
            sum("isolatedSet" in r for r in rows)==85 and
            len({r["isolatedSet"] for r in rows if "isolatedSet" in r})==19 and
            {r["id"] for r in rows if r.get("isolatedSet")==81}==set(range(13388,13393)) and
            {r["id"] for r in rows if r.get("isolatedSet")==162}=={6473,10410,10411,10412} and
            all(omitted[str(i)]=="StatBonusArmor has no verified market conversion for spec"
                for i in [22302,22303,22311,22313]) and
            all(isolated_member(r,membership,definitions) for r in rows) and
            {str(i) for i in set(expected)-checked}==set(omitted) and checked<=set(expected) and
            Counter(omitted.values())=={"Weapon or ranged slot":293,"Conditional effect or set":91,
                "Extra scaling effects":16,"StatBonusArmor has no verified market conversion for spec":29,
                "StatSpellPiercing has no verified market conversion for spec":14} and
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
    slots={"1":"neck","10":"finger1","5":"wrist","8":"legs","3":"back","7":"waist","6":"hands"}
    suffixes = {}
    for key, item in row["changes"].items():
        if set(item) == {"id"}:
            continue
        if (key != "10" or set(item) != {"id", "randomSuffix"} or
                type(item["randomSuffix"]) is not int or item["randomSuffix"] <= 0 or
                not any(c["slot"] == "Finger1" and c.get("acquisition") == "market" and c["item"] == item
                        for c in run[goal]["changes"])):
            return False
        suffixes[slots[key]] = item["randomSuffix"]
    return (matches_replay(run,goal,row) and check==run["native" if goal=="bestDps" else "nativeValue"]
            and check["preset"]==row["spec"] and check["engine"]=="ForeverSims" and check["revision"]==revision
            and check.get("randomSuffixes", {}) == suffixes
            and check["changes"]=={slots[k]:item["id"] for k,item in row["changes"].items()}
            and check["emptySlots"]==[slots[k] for k in row["changes"]]
            and check["iterations"]==750 and check["seed"]==3241701 and check["duration"]==120
            and check["baseline"]>0 and check["dps"]>0 and check["standardError"]>=0
            and all(math.isfinite(check[k]) for k in ("gain","baseline","dps","standardError"))
            and math.isclose(check["dps"]-check["baseline"],check["gain"],abs_tol=1e-7,rel_tol=0))


def localized_comparison(runs, names, table):
    by_id={row["id"]:row for row in names["rows"]}
    source={drop["npcId"]:(zone["zoneId"],drop["boss"].strip().replace(chr(92)+'"', '"'))
            for slug,zone in table["sources"].items() if slug not in RAIDS for drop in zone["drops"]}
    if not (len(names["rows"])==len(by_id)==178 and len(source)==238 and
            source.get(261993)==(16667,"King Op") and
            all(source[k]==(r["zone"],r["en"]) and r["ru"]!=r["en"] for k,r in by_id.items())):
        return False
    for run in runs:
        for screen in run["rows"]:
            ru=screen["lang"]=="ru"
            expected=[by_id[k]["ru" if ru else "en"] for k in (10502,10504,10505,10507,10901,11261)]
            matrix=screen["matrix"]
            dps=("%.2f"%run["bestDps"]["dps"]).rstrip("0").rstrip(".")
            if (screen["clipped"] is not False or screen["bosses"]!=expected or
                    screen["headings"]!=(["Режим","Быстрый","Полный"] if ru else ["Search","Quick","Full"]) or
                    matrix!=[["2","2"],[dps.replace(".",",") if ru else dps]*2,["0","0"],["—","—"]]):
                return False
    return len(runs)==2 and all(len(r["rows"])==4 and
        {(v["lang"],v["width"]) for v in r["rows"]}==SCREENS for r in runs)


def check_sets(runs, replay, worker, engine, revision, hunter=False):
    index,slot,zone,item,other,npcs,spec=(
        (8,"Legs","wailing-caverns",10410,6473,{3669},"hunter-marksmanship") if hunter else
        (5,"Wrist","scholomance",14629,14626,{10502,10504,10505,10507,10901,11261},"mage-fire"))
    if not (len(runs)==len(replay["rows"])==2 and replay["engine"]==engine and replay["revision"]==worker and
            replay["seed"]==3241701 and replay["iterations"]==750 and [r["companion"] for r in runs]==[None,other]):
        return False
    for run,row in zip(runs,replay["rows"],strict=True):
        pair=bool(run["companion"])
        w=run["bestDps"]
        change,=w["changes"]
        screens=run["rows"]
        if not (run["revision"]==worker and row["spec"]==spec and run["engineRevision"]==engine and run["source"]=="loot" and
                run["foreignGuestHTTP"]==404 and run["domainExhausted"] and run["mode"]=="full" and
                run["locations"]==[zone] and run["slots"]==[index] and run["budgetCopper"]==0 and
                run["scored"]==2 and run["simulationFights"]==1500 and confirmed(w,run["baselineDps"],0) and
                change["slot"]==slot and change["oldItem"]=={} and change["item"]=={"id":item} and
                change["acquisition"]=="loot" and not w["purchases"] and
                {s["npcId"] for s in change["sources"]}==npcs and
                all(s["location"]==zone for s in change["sources"]) and
                row["members"]==([other,item] if pair else [item]) and matches_replay(run,"bestDps",row) and
                len(screens)==4 and {(r["lang"],r["width"]) for r in screens}==SCREENS and
                all(not r["errors"] and r["overflow"]==0 and r["line"] and ("DPS · Δ" in r["line"])!=pair
                    for r in screens)):
            return False
        if pair:
            if not (native_refusal(run["native"]) and native_refusal(row["presetCheck"])):
                return False
        elif not native_match(run,row,"bestDps",revision):
            return False
    return True


def armor_views(controls,views):
    expected={r["spec"]:r for r in controls if r["spec"] in ("warrior-fury","rogue-combat")}
    if len(views)!=len(expected) or len(expected)!=2 or {r["spec"] for r in views}!=set(expected):
        return False
    for view in views:
        screens=view["rows"]
        if ({k:v for k,v in view.items() if k!="rows"}!=expected[view["spec"]] or
                len(screens)!=4 or {(s["lang"],s["width"]) for s in screens}!=SCREENS):
            return False
        for screen in screens:
            ru=screen["lang"]=="ru"
            if (screen["errors"] or screen["overflow"]!=0 or screen["clipped"] is not False
                    or screen["bosses"]!=(["Джандис Баров"] if ru else ["Jandice Barov"])
                    or screen["headings"]!=(["Режим","Быстрый","Полный"] if ru else ["Search","Quick","Full"])
                    or screen["matrix"][0]!=["2","2"] or screen["matrix"][2:]!=[["0","0"],["—","—"]]):
                return False
            line=screen["line"]
            if view["spec"]=="rogue-combat":
                if line!=("На этом примере замену воспроизвести нельзя." if ru else "This preset cannot reproduce the swap."):
                    return False
            elif "DPS · Δ" not in line or " ± " not in line or " → " not in line:
                return False
    return True


def armor_swaps(before,after,proof,worker,engine,revision):
    controls={"warrior-fury","rogue-combat","paladin-retribution","druid-balance","shaman-elemental"}
    if not (len(before)==len(after)==len(proof["rows"])==len(controls)
            and {r["spec"] for r in after}==controls and proof["revision"]==worker
            and proof["engine"]==engine and proof["iterations"]==750 and proof["seed"]==3241701):
        return False
    for old,run,row in zip(before,after,proof["rows"],strict=True):
        spec=run["spec"]
        index,slot,location,item,npc=((7,"Waist","the-drowned-city",274605,260042)
            if spec in ("druid-balance","shaman-elemental") else (3,"Back","scholomance",18689,10503))
        winner=run["bestDps"]
        if not (old["revision"]=="20c0290cc2768556d702a1880f6863f7f33bd10d" and
                old["revision"]!=worker and native_refusal(old["native"])
                and run==old|{"native":run["native"],"revision":worker} and run["engineRevision"]==engine
                and run["engine"]=="WoWSims Forever" and run["source"]=="loot" and run["mode"]=="full"
                and run["locations"]==[location] and run["slots"]==[index] and run["foreignGuestHTTP"]==404
                and run["domainExhausted"] is True and run["scored"]==2 and run["simulationFights"]==1500
                and winner["gain"]>1.96*winner["gainStandardError"]>=0 and winner["copper"]==0
                and winner["lots"]==winner["purchases"]==[] and len(winner["changes"])==1
                and math.isclose(winner["gain"],winner["dps"]-run["baselineDps"],rel_tol=0,abs_tol=1e-8)):
            return False
        change=winner["changes"][0]
        if not (change["slot"]==slot and change["item"]=={"id":item} and change["oldItem"]=={}
                and change["acquisition"]=="loot"
                and [(s["location"],s["npcId"]) for s in change["sources"]]==[(location,npc)]
                and matches_replay(run,"bestDps",row)):
            return False
        if spec=="rogue-combat":
            if not (native_refusal(run["native"]) and native_refusal(row["presetCheck"])):
                return False
        elif not native_match(run,row,"bestDps",revision):
            return False
    return True


def armor_placement(row, first):
    import re
    spec=row["spec"]
    scale=4.6 if spec=="druid-balance" else 1.0
    applies=spec in {"druid-balance","paladin-retribution","shaman-elemental","warrior-fury"}
    expected=row["amount"]*scale
    if not (expected>0 and all(math.isclose(row[k],expected,rel_tol=0,abs_tol=1e-8)
                               for k in ("nativeDelta","baseDelta","fieldDelta")) and
            math.isclose(row["bonusDelta"],expected if applies else 0,rel_tol=0,abs_tol=1e-8)):
        return False
    if not applies:
        return not any(k in row for k in ("direct","probe","iterations"))
    return (row["iterations"]==(750 if first else 64) and row["direct"]==row["probe"] and
            bool(re.fullmatch(r"[a-f0-9]{64}",row["direct"])))


def armor_controls(audit,report,engine):
    rows=audit["rows"]
    keys=sorted((r["spec"],r["id"],r["slot"],r["amount"]) for r in rows)
    # Pin every measured class, item, legal position and raw value.
    digest=hashlib.sha256(json.dumps(keys,separators=(",",":")).encode()).hexdigest()
    excluded={int(k) for k,v in report["excluded"].items() if v.startswith("StatBonusArmor ")}
    if not (audit["catalog"]==report["catalog"] and audit["reference"]==engine and
            audit["native"]==report["revision"] and len(keys)==len(set(keys))==165 and
            digest=="754514c506c9eb5052bc30d67ebc9d27f508b23c3909a9ee6c372f26a682f1ed" and
            {r["id"] for r in rows}==excluded and sum("probe" in r for r in rows)==90 and
            len({r["id"] for r in rows if "probe" in r})==25):
        return False
    seen=set()
    for row in rows:
        if not armor_placement(row,row["spec"] not in seen):
            return False
        seen.add(row["spec"])
    return True


def paired_samples(row):
    from statistics import mean, stdev
    from struct import pack
    series=row["samples"]
    if set(series)!={"single","active","disabled","restored","removed","baseline","lost"}:
        return False
    if not all(len(v)==750 and all(math.isfinite(x) and x>0 for x in v) for v in series.values()):
        return False
    if row["digests"]!={k:hashlib.sha256(pack("<750d",*v)).hexdigest() for k,v in series.items()}:
        return False
    if not (series["active"]==series["restored"] and series["disabled"]==series["removed"] and
            series["baseline"]==series["lost"] and series["active"]!=series["disabled"] and
            all(row[k]==mean(series[k]) for k in ("active","disabled","single"))):
        return False
    for a,b,gain,error in [("active","disabled","gain","standardError"),("lost","active","loss","lossStandardError")]:
        values=[x-y for x,y in zip(series[a],series[b],strict=True)]
        if row[gain]!=mean(values) or row[error]!=stdev(values)/math.sqrt(750):
            return False
    return True


def pair_effects(proof,mage,hunter,engine):
    if (proof["engine"]!=engine or proof["iterations"]!=750 or proof["seed"]!=3241701 or
        proof["seconds"]!=120 or len(proof["rows"])!=2):
        return False
    cases=[(mage,"mage-fire",122,1299734,"StatHitRating",5,[14626,14629]),
           (hunter,"hunter-marksmanship",162,9106,"StatIntellect",10,[6473,10410])]
    for row,(runs,spec,key,spell,stat,value,members) in zip(proof["rows"],cases,strict=True):
        if not (paired_samples(row) and row["spec"]==spec and row["setId"]==key and row["spell"]==spell and
                row["stat"]==stat and row["value"]==value and row["members"]==members and
                row["gain"]>1.96*row["standardError"] and
                all(math.isclose(x,y,rel_tol=0,abs_tol=1e-8) for x,y in (
                    (row["single"],runs[0]["bestDps"]["dps"]),(row["active"],runs[1]["bestDps"]["dps"]),
                    (row["loss"],-runs[1]["bestDps"]["gain"]),(row["lossStandardError"],runs[1]["bestDps"]["gainStandardError"])))):
            return False
    return True


def threshold_samples(row):
    from statistics import mean, stdev
    from struct import pack
    samples=row["samples"]
    if (set(samples)!={"before","after","withoutBefore","withoutAfter"} or
        not all(len(v)==750 and all(type(x) in (float,int) and math.isfinite(x) and x>0 for x in v)
                for v in samples.values()) or
        row["digests"]!={k:hashlib.sha256(pack("<750d",*v)).hexdigest() for k,v in samples.items()}):
        return False
    a,b=samples["before"],samples["after"]
    left,right=samples["withoutBefore"],samples["withoutAfter"]
    if (a!=left)!=bool(row["lost"]) or (b!=right)!=bool(row["gained"]):
        return False
    total=[y-x for x,y in zip(a,b,strict=True)]
    without=[y-x for x,y in zip(left,right,strict=True)]
    effects=[y-x for y,x in zip(total,without,strict=True)]
    return (row["baseline"]==mean(a) and row["dps"]==mean(b) and row["gain"]==mean(total)
            and row["error"]==stdev(total)/math.sqrt(750) and row["withoutGain"]==mean(without)
            and row["contribution"]==mean(effects) and row["standardError"]==stdev(effects)/math.sqrt(750))


def threshold_views(views,effect):
    if len(views)!=4 or {(v["lang"],v["width"]) for v in views}!=SCREENS:
        return False
    for v in views:
        ru=v["lang"]=="ru"
        def number(n):
            text=(("%.2f"%n).rstrip("0").rstrip("."))
            return text.replace(".",",") if ru else text
        def signed(n):
            return ("+" if n>0 else "")+number(n)
        lines=[("Вклад комплектов" if ru else "Set bonuses")+" · "+signed(effect["gain"])+" DPS"]
        for key,label in (("gained","Получено" if ru else "Gained"),("lost","Потеряно" if ru else "Lost")):
            lines.extend(label+" · "+b["name"]+" ×"+str(b["count"]) for b in effect[key])
        lines.append(("Без изменения бонусов" if ru else "Item change alone")+" · "+signed(effect["withoutGain"])+" DPS")
        lines.append(("Вклад бонусов уже в итоге" if ru else "Bonus effect included in total")+" · "+
                     signed(effect["gain"])+" ± "+number(effect["standardError"])+" DPS")
        lines.append("WoWSims · 750 "+("боёв" if ru else "fights"))
        if v["errors"] or v["overflow"]!=0 or v["clipped"] is not False or v["setLines"]!=lines:
            return False
    return True


def set_transitions(mage,hunter,before,changes,direct,pairs,engine,worker):
    if (len(mage)!=2 or len(hunter)!=2 or len(before)!=2 or len(changes)!=2 or len(direct["rows"])!=4
            or direct["engine"]!=engine or direct["iterations"]!=750 or direct["seed"]!=3241701
            or any("setEffects" in run or any("setLines" in v for v in run["rows"]) for run in (mage[0],hunter[0]))):
        return False
    cases=[
        ("mage-fire",5,"scholomance",0,14629,[],[[122,2]]),
        ("hunter-marksmanship",8,"wailing-caverns",0,10410,[],[[162,2]]),
        ("hunter-marksmanship",8,"dire-maul",10410,18524,[[162,2]],[]),
        ("hunter-marksmanship",8,"stratholme",10410,16678,[[162,2]],[[186,3]]),
    ]
    names={122:"Necropile Raiment",162:"Embrace of the Viper",186:"Beaststalker Armor"}
    def labels(parts):
        return [dict(id=k,count=n,name=names[k]) for k,n in parts]
    for i,(run,row,case) in enumerate(zip([mage[1],hunter[1],*changes],direct["rows"],cases,strict=True)):
        spec,slot,zone,old,item,lost,gained=case
        winner=run["bestDps"]
        if not (threshold_samples(row) and row["zone"]==zone and row["spec"]==spec and row["slot"]==slot
                and row["oldItem"]==old and row["item"]==item and row["lost"]==lost and row["gained"]==gained
                and run["engineRevision"]==engine and run["revision"]==worker and run["mode"]=="full"
                and run["locations"]==[zone] and run["slots"]==[slot] and run["domainExhausted"]
                and run["foreignGuestHTTP"]==404 and run["source"]=="loot" and run["budgetCopper"]==0
                and len(winner["changes"])==1 and confirmed(winner,run["baselineDps"],0)
                and set(run["setEffects"])=={"bestDps"}):
            return False
        if i<2:
            pair=pairs["rows"][i]["digests"]
            if row["digests"]["after"]!=pair["active"] or row["digests"]["withoutAfter"]!=pair["disabled"]:
                return False
        else:
            previous=before[i-2]
            swap=winner["changes"][0]
            if (previous["revision"]!="3878a44cec9eba64d8f1d85bfe4fa844ec987ef7" or worker==previous["revision"]
                    or previous|{"revision":worker}!={k:v for k,v in run.items() if k not in ("rows","setEffects")}
                    or run["spec"]!=spec or swap["slot"]!="Legs" or swap["item"]!={"id":item}
                    or swap["oldItem"]!={"id":old} or swap["acquisition"]!="loot" or not native_refusal(run["native"])
                    or [(s["location"],s["npcId"]) for s in swap["sources"]]!=[(zone,11501 if i==2 else 10440)]):
                return False
        effect=run["setEffects"]["bestDps"]
        if not (effect["lost"]==labels(lost) and effect["gained"]==labels(gained)
                and effect["iterations"]==750 and effect["controlFights"]==(1500 if i==3 else 750)
                and threshold_views(run["rows"],effect) and
                all(math.isclose(x,y,rel_tol=0,abs_tol=1e-8) for x,y in (
                   (row["baseline"],run["baselineDps"]),(row["dps"],winner["dps"]),
                   (row["gain"],winner["gain"]),(row["error"],winner["gainStandardError"]),
                   (row["withoutGain"],effect["withoutGain"]),(row["contribution"],effect["gain"]),
                   (row["standardError"],effect["standardError"]),(effect["gain"]+effect["withoutGain"],winner["gain"])))):
            return False
    return True


MOB_DOMAIN="667e7a70a5fd2a4644ef3c789825cec00d04ff69000d853bd9ae525650659bb9"


def creature_interactions(data, engine, catalog):
    if (data["reference"]!=engine or data["catalog"]!=catalog or data["iterations"]!=750
            or data["seed"]!=3241701 or len(data["rows"])!=6):
        return False
    for pos,row in enumerate(data["rows"]):
        spec,item=("hunter-marksmanship",11628) if pos<2 else ("warlock-destruction",2169)
        same=pos in (1,5)
        hashes,values=row["scores"],row["dps"]
        if not (row["spec"]==spec and row["item"]==item and row["neutral"] is bool(pos%2)
                and row["noPetOverride"] is (pos>=4) and row["different"]==(0 if same else 750)
                and set(hashes)==set(values)=={"active","removed","restored"}
                and all(len(bytes.fromhex(h))==32 for h in hashes.values())
                and (hashes["active"]==hashes["restored"]) is same
                and all(0<x<math.inf for x in values.values()) and values["active"]>values["removed"]
                and math.isclose(values["restored"]-values["active"],row["gap"],rel_tol=0,abs_tol=1e-8)
                and (row["gap"]==row["error"]==0 if same else row["gap"]>1.96*row["error"]>=0)):
            return False
    return data["rows"][2]["gap"]>data["rows"][3]["gap"]>0


def mob_domain(ref,probe,table,engine,native,catalog):
    if not (ref["reference"]==table["reference"]==engine and probe["native"]==table["native"]==native
            and ref["catalog"]==table["catalog"]==probe["catalog"]==catalog
            and ref["iterations"]==probe["iterations"]==750 and ref["seed"]==probe["seed"]==3241701
            and len(ref["rows"])==66 and len(probe["rows"])==132
            and hashlib.sha256(json.dumps(table,sort_keys=True,separators=(",",":")).encode()).hexdigest()==MOB_DOMAIN):
        return False
    def key(r):
        return r["spec"],r["id"],r["slot"]
    def digest(v):
        return isinstance(v,str) and len(v)==64 and all(c in "0123456789abcdef" for c in v)
    indexed={(*key(r),r["creature"]):r for r in probe["rows"]}
    if len(indexed)!=132 or len({key(r) for r in ref["rows"]})!=66:
        return False
    expected=[]
    for r in ref["rows"]:
        if not (r["inactive"]==r["disabled"] and 0<=r["different"]<=750 and
                (r["active"]==r["restored"])==(r["different"]==0) and
                (r["active"]!=r["removed"] or (r["gain"]==0 and r["error"]==0)) and
                all(digest(r[k]) for k in ("active","inactive","disabled","removed","restored")) and
                math.isfinite(r["gain"]) and 0<=r["error"]<math.inf and r["creature"] in (1,2,4,6,8)):
            return False
        for target in (3,r["creature"]):
            trial=indexed[(*key(r),target)]
            if not (trial["active"] is (target!=3) and trial["routes"]==r["routes"]
                    and digest(trial["direct"]) and trial["direct"]==trial["probe"] and 0<trial["dps"]<math.inf):
                return False
            if target==3 or r["different"]==0:
                expected.append([*key(r),target])
        # Do not count the always-present base stats as a conditional gain.
        ordinary=indexed[(*key(r),3)]["stats"]
        boosted=indexed[(*key(r),r["creature"])]["stats"]
        increment={}
        if set(r["bonus"])=={"14","15"} and r["bonus"]["14"]==r["bonus"]["15"]:
            increment["attackPower"]=r["bonus"]["14"]
            if r["spec"]=="paladin-retribution":
                increment["rangedAttackPower"]=r["bonus"]["15"]
        elif set(r["bonus"])=={"5"}:
            increment["spellPower"]=r["bonus"]["5"]
            if r["spec"]!="paladin-retribution":
                increment["spellDamageOnly"]=r["bonus"]["5"]
        else:
            return False
        if boosted!=ordinary|{k:ordinary.get(k,0)+v for k,v in increment.items()}:
            return False
    return sorted(expected)==table["placements"]


def mob_views(run):
    rows=run["rows"]
    if len(rows)!=4 or {(r["lang"],r["width"]) for r in rows}!=SCREENS:
        return False
    n=run["native"]
    if not isinstance(n,dict):
        return False
    if "unsupported" in n:
        if not native_refusal(n):
            return False
    elif any(
            type(n.get(k)) not in (int,float) or not math.isfinite(n[k])
            for k in ("baseline","dps","gain","standardError")):
        return False
    for row in rows:
        ru=row["lang"]=="ru"
        if row["overflow"]!=0 or row["clipped"] is not False or row["errors"]:
            return False
        if n.get("unsupported"):
            if ("bonus" in row or row["line"]!=("На этом примере замену воспроизвести нельзя." if ru
                    else "This preset cannot reproduce the swap.")):
                return False
            continue
        expected=hands.comparison_line(n,ru)
        active=run["creature"]=="Beast"
        label=(("Зверь · Бонус предмета действует против этой цели" if active else
                "Дракон · Бонус предмета не действует против этой цели") if ru else
               ("Beast · Item bonus active against this target" if active else
                "Dragonkin · Item bonus inactive against this target"))
        if (row.get("bonus")!=label or n.get("bonusActive") is not active
                or n.get("targetType")!=(1 if active else 3) or row["line"]!=expected):
            return False
    return True


def mob_searches(before,after,proof,worker,engine,native):
    cases=[("paladin-retribution",3,"Beast"),("paladin-retribution",3,"Dragonkin"),
           ("hunter-marksmanship",6,"Beast"),("paladin-retribution",6,"Beast"),
           ("rogue-combat",6,"Beast"),("rogue-combat",6,"Dragonkin")]
    if not (len(before)==len(after)==len(proof["rows"])==6 and proof["revision"]==worker
            and proof["engine"]==engine and proof["iterations"]==750 and proof["seed"]==3241701):
        return False
    def primary(r):
        return {k:v for k,v in r.items() if k not in ("revision","native","rows")}
    for (spec,index,target),old,run,row in zip(cases,before,after,proof["rows"],strict=True):
        ident,slot,location,npc=(6314,"Back","shadowfang-keep",3927) if index==3 else (7756,"Hands","scarlet-monastery",3974)
        w=run["bestDps"]
        if not (old["revision"]=="32602613f796c977b8c66d4c0bc8d01608b817c2" and worker!=old["revision"]
                and (native_refusal(old.get("native")) if target=="Dragonkin" else old.get("native") is None)
                and run["revision"]==worker and run["engineRevision"]==engine and primary(old)==primary(run)
                and run["spec"]==spec and run["creature"]==row["creature"]==target and run["source"]=="loot"
                and run["engine"]=="WoWSims Forever" and run["mode"]=="full" and run["domainExhausted"] is True
                and run["slots"]==[index] and run["locations"]==[location] and run["foreignGuestHTTP"]==404
                and run["scored"]==(2 if spec=="rogue-combat" else 3) and run["simulationFights"]==750*run["scored"]
                and run["budgetCopper"]==w["copper"]==0 and w["purchases"]==w["lots"]==[]
                and len(w["changes"])==1 and w["gain"]>1.96*w["gainStandardError"]>=0
                and math.isclose(w["dps"]-run["baselineDps"],w["gain"],abs_tol=1e-8,rel_tol=0)
                and matches_replay(run,"bestDps",row) and mob_views(run)):
            return False
        change=w["changes"][0]
        if not (change["slot"]==slot and change["oldItem"]=={} and change["item"]=={"id":ident}
                and change["acquisition"]=="loot" and [(s["location"],s["npcId"]) for s in change["sources"]]==[(location,npc)]):
            return False
        if spec=="hunter-marksmanship":
            if not (native_refusal(run["native"]) and native_refusal(row["presetCheck"])):
                return False
        elif not native_match(run,row,"bestDps",native):
            return False
    return True


def price_comparison(before,after):
    # The same market snapshot and search must survive the UI change intact.
    if ({k:v for k,v in before.items() if k!="rows"}!={k:v for k,v in after.items() if k!="rows"}
            or any(len(r["rows"])!=4 or {(v["lang"],v["width"]) for v in r["rows"]}!=SCREENS
                   for r in (before,after))):
        return False
    free,paid=after["bestDps"],after["bestValue"]
    lead=free["dps"]-paid["dps"]
    if not (free["copper"]==0 and free["purchases"]==[] and 0<paid["copper"]<=after["budgetCopper"]
            and math.isfinite(lead) and lead>=0.005):
        return False
    for v in after["rows"]:
        ru=v["lang"]=="ru"
        def number(n,places):
            text=(f"{n:.{places}f}").rstrip("0").rstrip(".")
            return text.replace(".",",") if ru else text
        price=number(paid["copper"]/10000,4)
        delta=number(lead,2)
        text=(f"{price} зол. · на {delta} DPS меньше, чем без покупки" if ru else
              f"{price} gold · {delta} DPS below the no-purchase option")
        old=v|{"views":{k:x for k,x in v["views"].items() if k!="comparison"}}
        if (old not in before["rows"] or v["overflow"] or v["errors"]
                or v["views"].get("comparison")!={"text":text,"collapsed":True,"reopened":True}):
            return False
    return True


def market_tooltips(run,report,shared_icon=False):
    if (run["revision"]!=report["revision"] or run["marketUpdated"]!=report["marketUpdated"]
            or len(report["tooltips"])!=16):
        return False
    seen=set()
    for row in report["tooltips"]:
        lang,width,key,index=(row[k] for k in ("lang","width","key","index"))
        k=(lang,width,key,index)
        if (k in seen or (lang,width) not in SCREENS or key not in ("dps","value")
                or type(index)!=int or index not in (0,1) or row["fits"] is not True
                or type(row["icon"])!=int or row["icon"]<=0):
            return False
        seen.add(k)
        choice=run["bestDps" if key=="dps" else "bestValue"]
        c=choice["changes"][index]
        if (row["item"]!=c["item"] or not row["expected"] or
                ((lang=="en" or c["item"].get("randomSuffix")) and row["expected"]!=c["name"])):
            return False
        if shared_icon and index==1:
            expected=({"id":11977,"randomSuffix":12730},"Serpentine Loop of Spirit") if key=="dps" else (
                {"id":5011},"Welken Ring")
            if row["icon"]!=133354 or (row["item"],row["expected"])!=expected:
                return False
    return True


def live_price_views(run):
    # A refreshed auction can move the fastest result from free to paid.
    # Preserve the keyboard disclosure test when free wins.
    fast,value=run["bestDps"],run["bestValue"]
    if not fast["copper"]:
        original=[v|{"views":{k:x for k,x in v["views"].items() if k!="comparison"}} for v in run["rows"]]
        return price_comparison(run|{"rows":original},run)
    return (0<value["copper"]<fast["copper"]<=run["budgetCopper"]
            and fast["dps"]>value["dps"] and value["gainPerGold"]>fast["gainPerGold"]>0
            and len(run["rows"])==4 and {(v["lang"],v["width"]) for v in run["rows"]}==SCREENS
            and all(not v["errors"] and not v["overflow"] and
                    v["views"].get("comparison")==dict(collapsed=False,heading=(
                        "Лучший прирост за золото" if v["lang"]=="ru" else "Best gain per gold"))
                    for v in run["rows"]))


def market_set_results(run,proof,snapshot,worker,engine):
    if not (run["revision"]==proof["revision"]==worker and run["engineRevision"]==proof["engine"]==engine
            and run["marketUpdated"]==proof["marketUpdated"] and price_matches(run,snapshot)
            and run["mode"]=="quick" and run["source"]=="combined" and run["locations"]==["scholomance"]
            and run["region"]=="eu" and run["house"]==111 and run["budgetCopper"]==10000
            and run["slots"]==[5,10] and run["foreignGuestHTTP"]==404 and len(proof["rows"])==2
            and len(run["rows"])==4 and {(v["lang"],v["width"]) for v in run["rows"]}==SCREENS
            and "bestValue" in run["setEffects"] and set(run["setEffects"])<={"bestValue","bestDps"}):
        return False
    for row,(goal,key) in zip(proof["rows"],[("bestDps","dps"),("bestValue","value")],strict=True):
        winner=run[goal]
        effect=run["setEffects"].get(goal)
        if not (row["goal"]==goal and threshold_samples(row) and
                all(math.isclose(x,y,abs_tol=1e-8,rel_tol=0) for x,y in (
                   (row["baseline"],run["baselineDps"]),(row["dps"],winner["dps"]),
                   (row["gain"],winner["gain"]),(row["error"],winner["gainStandardError"])))):
            return False
        changes={c["slot"]:c for c in winner["changes"]}
        if (len(changes)!=len(winner["changes"]) or not set(changes)<={"Wrist","Finger1"}
                or any(c["oldItem"]!={} for c in changes.values())):
            return False
        wrist=changes.get("Wrist",{})
        if not effect:
            if (wrist.get("item")=={"id":14629} or row["lost"] or row["gained"]
                    or any(v["views"][key] is not None for v in run["rows"])):
                return False
            continue
        if not (wrist["item"]=={"id":14629} and wrist["acquisition"]=="loot" and
                {s["npcId"] for s in wrist["sources"]}=={10502,10504,10505,10507,10901,11261} and
                all(s["location"]=="scholomance" for s in wrist["sources"]) and
                (goal!="bestValue" or (winner["copper"]>0 and changes["Finger1"]["acquisition"]=="market"))
                and row["gained"]==[[122,2]] and row["lost"]==effect["lost"]==[]
                and effect["gained"]==[{"id":122,"name":"Necropile Raiment","count":2}]
                and effect["iterations"]==effect["controlFights"]==750
                and all(math.isclose(x,y,abs_tol=1e-8,rel_tol=0) for x,y in (
                    (row["contribution"],effect["gain"]),(row["withoutGain"],effect["withoutGain"]),
                    (row["standardError"],effect["standardError"])))):
            return False
        for screen in run["rows"]:
            lines=screen["views"][key]
            ru=screen["lang"]=="ru"
            if (screen["errors"] or screen["overflow"]!=0 or len(lines)!=4
                    or lines[0]!=("Получено" if ru else "Gained")+" · Necropile Raiment ×2"
                    or lines[3]!="WoWSims · 750 "+("боёв" if ru else "fights")):
                return False
            for line,value in zip(lines[1:3],(effect["withoutGain"],effect["gain"]),strict=True):
                amount=("%.2f"%value).rstrip("0").rstrip(".")
                if ("+" if value>0 else "")+(amount.replace(".",",") if ru else amount) not in line:
                    return False
    return True


def wowhead_observation(observed,route,item):
    return (route["location"]=="scholomance" and route["npcId"]==10506 and item==13960
            and observed==dict(npc=10506,item=13960,provider="Wowhead",percent=18.96,
                               href="https://www.wowhead.com/forever/item=13960/heart-of-the-fiend",
                               minutesForTen=52.7,minutesForTwenty=105.5))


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
                and probes["engine"]==read("replay-final/wowsims")["engine"] and route_coverage(table,probes)
                and live_artifacts(read("forever-dev-art"),table,read("forever-roll-icons"),read("forever-local-icons")))
    def rolls():
        replay=read("forever-suffix-replay")
        return (replay["engine"]==read("replay-final/wowsims")["engine"] and
                roll_catalog(read("suffix-drops"),read("replay-final/drops"),replay,read("forever-roll-icons")))
    def controlled_bank():
        return bank_control(read("forever-bank-format"),read("forever-bank-dev"),read("forever-bank-replay"),
                            read("replay-final/wowsims")["engine"],read("dev-smoke")["foreverWorker"])
    def copies():
        return bag_copies(read("forever-bag-copies"),read("forever-bag-replay"),read("dev-smoke"),
                          read("replay-final/wowsims")["engine"])
    def bags():
        return bag_proof(read("forever-bag-format"),read("forever-bag-dev"),read("forever-bag-ui"),
                         read("dev-smoke"),read("forever-roll-domain"))
    def roll_winner():
        return conditional_winner(read("forever-roll-dev"),read("forever-roll-winner"),read("forever-roll-ui"),
                                  read("suffix-drops"),read("dev-smoke"),read("forever-roll-domain"))
    def roster():
        audit=read("replay-final/drops")["locations"]
        reference=read("raid-evidence")
        indirect=read("onyxia-sources")
        if all(audit[k]["status"]=="awaitingEvidence" for k in RAIDS):
            if not raid_guard(read("forever-raid-guard"),read("dev-smoke")["foreverWorker"],
                              read("replay-final/wowsims")["engine"],read("forever-set-dev")[0]):
                return False
        expected={15138:{19093},15141:{19106},18403:{7491,7496},18404:{7491,7496},18406:{7491,7496}}
        if (indirect["catalog"]!=read("verified-loot")["catalog"] or indirect["zone"]!=2159 or
            len(indirect["controls"])!=5 or {r["id"] for r in indirect["controls"]}!=set(expected)):
            return False
        for row in indirect["controls"]:
            key,field=("crafted","spellId") if row["id"] in (15138,15141) else ("quest","id")
            if (row["result"]!="noDrop" or any(set(x)!={key} for x in row["sources"]) or
                {x[key][field] for x in row["sources"]}!=expected[row["id"]]):
                return False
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
        membership,definitions=read("native-membership"),read("native-sets")
        return (set_catalog(membership,inputs["native-sets"],inputs["native-membership"]) and
                definitions["revision"]==read("replay-final/wowsims")["engine"] and
                native_vectors(read("verified-loot"),read("replay-final/native-drops"),
                               read("replay-final/foreversims")[0]["revision"],inputs["verified-loot"],membership,definitions))
    def armor_dev():
        return armor_swaps(read("forever-armor-before"),read("forever-armor-dev"),read("forever-armor-replay"),
            read("dev-smoke")["foreverWorker"],read("replay-final/wowsims")["engine"],
            read("replay-final/foreversims")[0]["revision"])
    def hunter_controls():
        runs=read("forever-hunter-dev")
        before=read("forever-hunter-before")
        return (len(before)==2 and all(native_refusal(r["native"]) and r["revision"]!=run["revision"] and
                {k:v for k,v in run.items() if k not in ("revision","native","rows","setEffects")}==
                {k:v for k,v in r.items() if k not in ("revision","native")}
                for run,r in zip(runs,before,strict=True)) and
                check_sets(runs,read("forever-hunter-replay"),read("dev-smoke")["foreverWorker"],
                           read("replay-final/wowsims")["engine"],read("replay-final/foreversims")[0]["revision"],True))
    def creature_controls():
        reference=read("forever-mob-reference")
        probe=read("forever-mob-native")
        report=read("replay-final/native-drops")
        interactions=read("forever-creature-interactions")
        return (inputs["forever-creature-interactions"]=="52d289bf9bda9bedb169c30a7e3098603241af80a6a34573224360508fcfae97"
                and creature_interactions(interactions,read("replay-final/wowsims")["engine"],report["catalog"])
                and inputs["forever-mob-reference"]=="85358c3b09bab0c22cd46ec1c3634101035158d5f5ab1f121a5de76415698212"
                and inputs["forever-mob-native"]=="2b59b63d92758d7eda9aaf0d53875a2dbeb9f352d55cdc7f2480786e8634a3f9"
                and mob_domain(reference,probe,read("native-mobs"),read("replay-final/wowsims")["engine"],
                               report["revision"],report["catalog"]))
    def creature_dev():
        runs=read("forever-mob-dev")
        return (mob_searches(read("forever-mob-before"),runs,read("forever-mob-replay"),
                    read("dev-smoke")["foreverWorker"],read("replay-final/wowsims")["engine"],
                    read("replay-final/native-drops")["revision"])
                and all((root/f"forever-mob-{r['spec']}-{r['slots'][0]}-{r['creature']}-{lang}-{width}.png").stat().st_size>10000
                        for r in runs for lang,width in SCREENS))
    def placement_controls(horde):
        table=read("native-horde" if horde else "native-hands")
        return (hands.reviewed(read("forever-hands-orc" if horde else "forever-hands"),table,
                               read("verified-loot"),read("replay-final/native-drops"),horde)
                and (horde or hands.baseline_proof(read("forever-baselines"),table)))
    def conditional_slots():
        prefix="forever-creature-slots"
        return (hands.conditional_searches(
                    *(read(prefix+"-"+tag) for tag in ("before","dev","primary","replay")),
                    read("dev-smoke")["foreverWorker"],read("replay-final/wowsims")["engine"],
                    read("replay-final/native-drops")["revision"],read("native-hands"),
                    read("native-creature-slots"),read(prefix+"-preview"))
                and all((root/f"{prefix}-{case['state']}-{lang}-{width}.png").stat().st_size>10000
                        for case in hands.slot_cases(True) for lang,width in SCREENS))
    def slot_results(horde):
        worker=read("dev-smoke")["foreverWorker"]
        engine=read("replay-final/wowsims")["engine"]
        native=read("replay-final/native-drops")["revision"]
        prefix="forever-uldaman" if horde else "forever-hands"
        before,after,proof=(read(prefix+"-"+tag) for tag in ("before","dev","replay"))
        if horde:
            checked=hands.faction_replay(before,read("forever-uldaman-preview"),engine,native,
                                         after,proof,worker)
            states=[f"{race}-{slot}" for race,slot,_ in hands.FACTIONS]
        else:
            checked=hands.searches(before,after,read("forever-hands-primary"),proof,worker,engine,
                                    native,read("native-hands"))
            states=[c["state"] for c in json.loads((hands.ROOT/"fixtures/forever-last-slots.json").read_bytes())]
        return checked and all((root/f"{prefix}-{state}-{lang}-{width}.png").stat().st_size>10000
                               for state in states for lang,width in SCREENS)
    def price_views():
        previous=read("forever-set-market-after-ui")
        free=read("forever-set-market-1718")
        paid=read("forever-set-market-1819")
        current=read("forever-set-market")
        worker="341b62ae407a4d4d815517901a785bf578651098"
        engine=read("replay-final/wowsims")["engine"]
        return (price_comparison(read("forever-set-market-before-ui"),previous)
                and previous["revision"]=="32602613f796c977b8c66d4c0bc8d01608b817c2"
                and previous|{"revision":worker}==free and paid["bestDps"]["copper"]>0
                and free["marketUpdated"]!=paid["marketUpdated"]
                and market_tooltips(paid,read("forever-market-tooltips-1819"),True)
                and market_tooltips(current,read("forever-market-tooltips"))
                and all((root/f"forever-market-ring-{key}-{lang}-{width}{stamp}.png").stat().st_size>10000
                        for key in ("dps","value") for lang,width in SCREENS for stamp in ("","-1819"))
                and all(live_price_views(run) and market_set_results(run,
                    read("forever-set-market-replay-"+stamp),read("forever-set-buyouts-"+stamp),worker,engine)
                    for run,stamp in ((free,"1718"),(paid,"1819")))
                and current["revision"]==read("dev-smoke")["foreverWorker"] and live_price_views(current)
                and all(current["marketUpdated"]!=old["marketUpdated"] or
                        old|{"revision":current["revision"]}==current for old in (free,paid))
                and all((root/f"forever-set-{state}-{lang}-{width}.png").stat().st_size>10000
                        for lang,width in SCREENS for state in
                        ("collapsed","market-before","market-1718","market-1819","market")))
    def set_market():
        return market_set_results(read("forever-set-market"),read("forever-set-market-replay"),
            read("forever-set-buyouts"),read("dev-smoke")["foreverWorker"],read("replay-final/wowsims")["engine"])
    def transitions():
        return set_transitions(read("forever-set-dev"),read("forever-hunter-dev"),read("forever-threshold-before"),
            read("forever-threshold-dev"),read("forever-threshold-direct"),read("forever-pair-effects"),
            read("replay-final/wowsims")["engine"],read("dev-smoke")["foreverWorker"])
    def pair_controls():
        return pair_effects(read("forever-pair-effects"),read("forever-set-dev"),read("forever-hunter-dev"),
                            read("replay-final/wowsims")["engine"])
    def set_controls():
        return check_sets(read("forever-set-dev"),read("forever-set-replay"),read("dev-smoke")["foreverWorker"],
                          read("replay-final/wowsims")["engine"],read("replay-final/foreversims")[0]["revision"])
    def localized():
        names=read("forever-boss-names")
        return (inputs["forever-boss-names"]=="919071ec88e774564f176792e7cc68ad79fb176be18552d6fa45b03b3e76423b" and
                localized_comparison(read("forever-set-dev"),names,read("verified-loot")))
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
                        r["views"][key].get("randomSuffixes",{})==run[field].get("randomSuffixes",{}) and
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
    def counted():
        return count_controls(read("item-counts"),read("forever-rate-review"),read("forever-counts-before"),
                              read("forever-counts-dev"),read("forever-counts-replay"),
                              read("replay-final/wowsims")["engine"],read("dev-smoke")["foreverWorker"])
    def rate_review():
        return missing_rates(read("forever-rate-review"),read("verified-loot"),read("observed-rates"),
                             inputs["verified-loot"],inputs["observed-rates"])
    def restored():
        return restored_drops(read("renamed-drops"),read("verified-loot"),read("dungeon-crosscheck"),
                              read("observed-rates"),read("replay-final/wowsims")["engine"],read("dev-smoke")["foreverWorker"],
                              read("forever-renamed-dev"),read("forever-renamed-replay"),
                              read("forever-renamed-ui"),read("forever-renamed-ui-replay"))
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
        external=set()
        archived=read("dev-smoke")["webImage"]=="wowarcana-dev-web:a02ef1867"
        for row in rows:
            change,=row["winner"]["changes"]
            route,=change["sources"]
            item=change["item"]["id"]
            index=str(route["npcId"])+"/"+str(item)
            rate=book[route["location"]]["samples"].get(index)
            screen=row["lang"],row["width"]
            if not rate:
                if archived:
                    if row["observed"] is not None:
                        return False
                elif not wowhead_observation(row["observed"],route,item):
                    return False
                external.add(screen)
                continue
            percent,kills,_=rate[:3]
            sample=row["observed"]
            if (sample["item"]!=item or sample["npc"]!=route["npcId"] or sample["kills"]!=kills
                    or sample["percent"]!=percent or abs(sample["minutesForTen"]-1000/percent)>.050001
                    or abs(sample["minutesForTwenty"]-2000/percent)>.050001):
                return False
            shown.add(screen)
        return shown==external==SCREENS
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
        return retail_browser(read("retail-browser"))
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
    def checked_healer_routes():
        models, proof = read("healer-swaps"), read("healer-routes")
        if "version" not in proof and not any((root / f"{name}.json").exists() for name in ("conditions", "echo")):
            return healer_routes(models, proof)  # Original archived report only.
        conditions, echo = read("conditions"), read("echo")

        if not current_healer_routes(models, proof, conditions, echo):
            return False
        from verify_healer_conditions import verify as verify_conditions
        from verify_holy_echo import verify as verify_echo
        other = verify_conditions(root / "conditions.json")
        priest = verify_echo(echo)
        return (other["searchTrials"] == 600 and other["controls"] == 486 and
                priest["searchTrials"] == 88 and priest["controls"] == 560)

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
        # Older measurements used another simulator. Never pair them with a different engine.
        if any("engine" in row for row in rows):
            return all(row.get("engine")==ROLE_ENGINE for row in rows) and tank_parity(rows,read("retail-role-audit"))
        return tank_parity(rows)
    def routes():
        swaps, extra = read("tank-swaps"), read("tank-extra-swaps")
        decisions = read("role-route-check")
        # Only the original two-profile archive may retain its old positive decisions.
        historical = inputs["role-route-check"] == "1c5d7d0b89d9ec66ad9f77a975b34b38ccb27e748f3f4f63366bcbf607ae0693"
        if historical:
            return not (root/"mixed").exists() and role_routes(swaps,extra,decisions,archived=True)
        if not role_routes(swaps,extra,decisions):
            return False
        from gear_tank_mixed import audit
        return audit(root/"mixed",live="dev") == {268:{"WRIST":251135,"FEET":251153},581:{"WRIST":251135}}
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
    for name,fn in [("dungeons",dungeons),("restoredDrops",restored),("missingRateReview",rate_review),("itemCountUI",counted),("dropEquipment",equipment),("conditionalCatalog",rolls),("conditionalWinner",roll_winner),("foreverBagFormat",bags),("foreverBagCopies",copies),("controlledBank",controlled_bank),("dungeonCrosscheck",secondary),("additionalUI",additional),("raidRoster",roster),("raidDrops",raids),("nativePresets",native),
            ("handArmor",lambda:inventory_audit.measurements(
                read("inventory-armor/final/hand-armor"),read("inventory-armor/repeat/hand-armor"),read("inventory-armor/native-hand-armor"))),
            ("inventorySearches",lambda:inventory_audit.inventory(*inventory_audit.inputs(
                lambda name:read("inventory-armor/"+name),read("dev-smoke")["foreverWorker"],root/"inventory-armor"))),
            ("conditionalControls",lambda:hands.conditional_controls(
                read("conditional-slots"),read("native-creature-slots"),read("conditional-negative"),
                read("replay-final/wowsims")["engine"],read("replay-final/native-drops"))),
            ("conditionalSearches",conditional_slots),
            ("handControls",lambda:placement_controls(False)),("hordeControls",lambda:placement_controls(True)),
            ("handSearches",lambda:slot_results(False)),("hordeSearches",lambda:slot_results(True)),
            ("nativeVectors",vectors),("armorControls",lambda:armor_controls(read("forever-armor-audit"),
                read("replay-final/native-drops"),read("replay-final/wowsims")["engine"])),
            ("setControls",set_controls),("hunterControls",hunter_controls),("armorSwaps",armor_dev),("armorViews",lambda:armor_views(read("forever-armor-dev"),read("forever-armor-ui-dev"))),("pairEffects",pair_controls),("setTransitions",transitions),("setMarket",set_market),("paidAlternative",price_views),("creatureControls",creature_controls),("creatureSearches",creature_dev),("localizedComparison",localized),("nativeUI",native_ui),("nineClasses",nine),("winnerReplay",direct),("mixedReceipt",combined),("mixedResume",continuation),("publishedRates",rates),("rareBossUI",rare),("devSmoke",smoke),("foreverPositiveUI",media),
            ("foreverNoGainUI",ui),("tier",tier),("tankParity",tanks),("roleCoverage",lambda:role_parity(read("retail-role-audit"))),
            ("tankAlternatives",lambda:tank_alternatives.verified(read("tank-direct-alternatives"),read("tank-alternatives"))),
            ("roleSwaps",lambda:role_swaps(read("retail-role-audit"),read("tank-swaps"))),("roleRoutes",routes),("queue",load),
            ("itemEffects",lambda:effects.valid(
                *(read("effect-searches/"+name) for name in ("before","after","replay","picker-effects")),
                read("dev-smoke"),root)),
            ("holyTalents",lambda:holy.verified(*(read("holy-"+k) for k in ("comparisons","grid","dbc")))),
            ("healerTiming",lambda:healing_audit.valid(
                *(read("healer-"+key) for key in healing_audit.FIELDS), read("retail-healer-dbc"))),
            ("healerRoutes",checked_healer_routes),
            ("retailBrowser",retail_ui),("healerScenarioAccounting",healing),
            ("vaultExportWeek",lambda:vault_export_week(read("retail-vault-week"),read("retail-import-check"))),
            ("retailNpc",lambda:npc_quotes(read("retail-npc-quotes"),read("retail-npc-live"),
                read("retail-npc-ring"),read("retail-npc-trinket"),read("retail-inventory-ranks"))),
            ("inventoryRanks",lambda:inventory_rank_proof(read("retail-inventory-ranks"))),
            ("rankBoundaries",ranks),("importedControl",inventory)]:
        verify(name,fn)
    return dict(checks=checks,sha256=inputs,scope="Numerical and browser evidence only. Manual criteria remain separate.")


if __name__=="__main__":
    result=evaluate(Path(sys.argv[1]))
    print(json.dumps(result,indent=2))
    sys.exit(0 if all(value=="pass" for value in result["checks"].values()) else 1)
