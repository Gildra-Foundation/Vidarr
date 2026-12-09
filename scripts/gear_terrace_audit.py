"""Reconcile the December evidence without changing earlier release reports."""
from gear_acceptance import CLASSES, SCREENS, confirmed, native_match, price_matches, raid_guard
from gear_mainhand_audit import NEW as OLD
from gear_regen_audit import pinned, read, require

NEW = "451872973b899383ba4077ff451015baa3d4c431"
ENGINE = "3e8c0ec07c76c20a0ca36284ecfc42a236276aa2"
ZONE = "shapers-terrace"
CASES = {6:280026,4:280027,16:280031,12:280032}


def audit(root, earlier, control):
    for phase in ("before","after","final"):
        smoke = read(root,"smoke-"+phase)
        expected = earlier if phase=="before" else earlier | dict(webImage="wowarcana-dev-web:"+NEW[:9],foreverWorker=NEW)
        require(smoke==expected | dict(checkedAt=smoke["checkedAt"]),"DEV environment changed")
    for folder,rev in ((root/"pre",OLD),(root,NEW)):
        require(raid_guard(read(folder,"forever-raid-guard"),rev,ENGINE,control | dict(revision=rev)),
                "Raid refusal matrix or positive control changed")
    review = read(root,"changes")
    for key in ("releaseRaids","candidateRaids"):
        rows = review[key]
        require(len(rows)==len({(r["raid"],r["encounter"]) for r in rows})==22 and
                [r.get("creatureId") for r in rows if r["matched"]]==[10184] and
                not any(r["rawNpcHits"] or r["items"] for r in rows),"Review new raid evidence")
    sources = review["sources"]
    require(len(sources)==10 and sum(not s["verified"] for s in sources)==6 and
            all(s["candidate"] and s["sample"] for s in sources),"Different source evidence")
    for name,digest in {
        "review":"b6b023275f5e3c9367c509dff523fda04043b84f535d37593500bd1f6584986a",
        "ranking":"2a1cfce0dafb164b59415a2c2b91625b0ab35498775bcd29db266a96127e1a50",
        "native":"6f371f412974eff8d52e6ce7593b8b0df84f90eb9de5c0861c5f0a7fdc8fed3f",
        "counts":"05b5019a51ac30e5717075bcc08175b470e535f14f86129e010c8c95b20519f4",
        "release":"fb2c3816521a2c4e851a650e1af2e6b60f6e5ea74da0828596415b6d14764165",
        "comparison":"73c7b6798d082a7b2b45dd826ebaa00c62af3d5bc517b6975d3045b34192e248",
        "disabled":"42eeef9ad2c0d7b2bb2d951e236a8b3e0b6ebb36b1072076ea5ac3c7a485ae45",
        "changes":"49564cb648db66d1623a022e8a2c79d2ebc1ee9b0219970b0eaa1a69a594bd03",
    }.items():
        pinned(root/(name+".json"),digest)
    require(read(root,"repeated")==read(root,"comparison"),"Different repeat")
    ranking = read(root,"ranking")
    require(ranking["reference"]==ENGINE,"Unexpected primary engine")
    native = read(root,"native")
    gains = {}
    for slot,item in CASES.items():
        before = read(root/"before",str(slot)+"-loot")
        require(before["revision"]==OLD and before["engineRevision"]==ENGINE and before["domainExhausted"]
                and before["mode"]=="full" and before["budgetCopper"]==0 and before["slots"]==[slot]
                and before["locations"]==[ZONE] and before["source"]=="loot","Wrong initial search")
        winner = before["bestDps"]
        change, = winner["changes"]
        require(change["item"]=={"id":item} and change["oldItem"]=={} and winner["copper"]==0 and
                winner["gain"]>1.96*winner["gainStandardError"] and not winner["purchases"],"Unconfirmed upgrade")
        gains[item] = winner["gain"]
        expected = {s["npcId"]:s for s in sources if s["id"]==item}
        key = {6:"hands",4:"chest",16:"wand",12:"trinket"}[slot]
        case = ranking["cases"][key]
        best = max(case["rows"],key=lambda r:r["dps"])
        require(best["id"]==case["winner"]==item and best["npcs"]==sorted(expected)
                and len(case["rows"])+1==before["scored"]==(3 if slot==4 else 2)
                and before["simulationFights"]==750*before["scored"]
                and abs(before["baselineDps"]-case["baseline"])<1e-8
                and abs(winner["dps"]-best["dps"])<1e-8
                and abs(winner["gain"]-best["dpsPerUnit"])<1e-8
                and abs(winner["gainStandardError"]-best["standardError"])<1e-8
                and native[key]==before["native"] and (native[key]=={"unsupported":True} if slot==12
                else native[key]["gain"]>1.96*native[key]["standardError"]), "Different independent result")
        for mode in ("loot","combined"):
            job = read(root/"after",f"{slot}-{mode}")
            routes = job["bestDps"]["changes"][0]["sources"]
            require(len(routes)==len(expected) and {r["npcId"] for r in routes}==expected.keys(),"Missing or duplicate boss")
            samples = {}
            for route in routes:
                npc = route["npcId"]
                proof = expected[npc]
                sample = proof["sample"]
                require(route["boss"]==proof["boss"] and route["location"]==ZONE and route["zoneId"]==16667
                        and (route in change["sources"] if proof["verified"] else
                             route["evidence"]==review["source"]+"#boss-"+str(sample[2])),"Wrong route")
                samples[f"{npc}/{item}"] = sample
            require(job["observedRates"]=={ZONE:dict(source=ZONE,samples=samples)}, "Missing or leaked rates")
            job["bestDps"]["changes"][0]["sources"] = change["sources"]
            require(job==before | dict(source=mode,revision=NEW,observedRates=job["observedRates"]),
                    "Scoring, cost, equipment, secondary comparison or scope changed")
    ui = read(root/"ui","forever-terrace-dev")
    job = read(root/"after","6-loot")
    require(ui["revision"]==NEW and ui["engine"]==ENGINE and ui["winner"]==job["bestDps"] and
            ui["observedRates"]==job["observedRates"] and ui["baseline"]==job["baselineDps"],"UI result mismatch")
    require(len(ui["rows"])==4 and {(r["lang"],r["width"]) for r in ui["rows"]}==SCREENS and
            all(r["minutes"]==54.9 and not r["overflow"] and not r["errors"] and
                (root/"ui"/f"forever-terrace-{r['lang']}-{r['width']}.png").read_bytes().startswith(b"\x89PNG")
                for r in ui["rows"]),"Incomplete Terrace browser matrix")
    return dict(gains=gains,newSources=6,searches=12,screens=4,raidRefusals=36,raidDrops=0)

def class_controls(root,revision=NEW):
    folder = root/"classes"
    nine = read(folder,"forever-nine-dev")
    mixed = read(folder,"forever-mixed-dev")
    replay = read(folder,"forever-winner-replay")
    require(len(nine)==9 and {r["spec"].split("-")[0] for r in nine}==CLASSES and
            len(replay["rows"])==11 and replay["engine"]==ENGINE and replay["revision"]==revision,
            "Incomplete class or engine coverage")
    require(mixed["source"]=="combined" and mixed["slots"]==[1,10] and
            price_matches(mixed,read(folder,"forever-mixed-buyouts")) and mixed["bestValue"]["copper"]>0
            and {r["acquisition"] for r in mixed["bestValue"]["changes"]}=={"loot","market"},
            "Unverified mixed receipt")
    controls = [(mixed,"bestDps"),(mixed,"bestValue")]
    for run in nine:
        require(run["source"]=="loot" and run["slots"]==[1] and run["domainExhausted"]
                and confirmed(run["bestDps"],run["baselineDps"],0),"Incomplete dungeon search")
        controls.append((run,"bestDps"))
    for (run,goal), row in zip(controls,replay["rows"],strict=True):
        require(run["foreignGuestHTTP"]==404 and run["revision"]==revision and run["engineRevision"]==ENGINE
                and native_match(run,row,goal,"ea291ead6723893c4e491197b2b6eb0fcb7b35a7"),
                "Different live and independent scores")
    return dict(classes=9,verifiedWinners=11,mixedCopper=mixed["bestValue"]["copper"],
                mixedGain=mixed["bestValue"]["gain"])
