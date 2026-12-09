"""Audit an active Book comparison and a replacement of an on-use item on DEV."""
from itertools import product
from math import isclose

from gear_acceptance import bank_control
from gear_regen_audit import read, require
from gear_utility_audit import coverage

OLD = "906c5d3dc8990d118cf88864e87c27c695132c40"
NEW = "a02ef186725180c47647e3929444ad662ea190d5"
WEB = "wowarcana-dev-web:" + NEW[:9]
PREVIOUS = (("forever-coverage","2546f8df07d2fd450051148c0a4a7209532090d1404214ffa5299a14012f6ba0"),
            ("remaining","e4e0d09a52d63d6f3e7f90e2b95f363886665604ef37862ddfa83923bfb5d414"))


def guardian(root):
    for spec in ("rogue-combat","warrior-fury"):
        r = read(root,spec)
        require(r["samples"]==750 and r["spec"]==spec and r["slot"]=="off_hand","Wrong guardian profile")
        actions = dict(r["actions"])
        if spec=="rogue-combat":
            casts,hits,damage = actions.pop("Summoned Skeleton - Melee")
            require(actions.pop("Summon Skeleton")==[750,0,0] and casts==23250 and
                    0<hits<casts and isclose(damage/90000,r["delta"]) and
                    isclose(r["delta"],r["events"]["skeletonDps"],rel_tol=0.02), "Wrong guardian damage")
        else:
            require(r["delta"]==r["events"]["skeletonDps"]==0 and r["after"]==r["baseline"],
                    "Idle guardian changed results")
        previous = read(root/"activation",spec+"-13353")
        require(actions==previous["native"]["actions"] and r["baseline"]==previous["native"]["after"]
                and r["primary"]==previous["measured"]["actual"], "Changed owner actions")
    swap, rank, live = [read(root,k) for k in ("swap","pool","book")]
    rogue = read(root,"rogue-combat")
    row, = [r for r in rank["rows"] if r["id"]==13353]
    best = max((r for r in rank["rows"] if r["dpsPerUnit"]>1.96*r["standardError"]),key=lambda r:r["dps"])
    require(row["sha"]==rogue["primary"] and swap["changes"]=={"off_hand":13353} and
            swap["summonedGuardian"]==11200 and swap["iterations"]==750 and isclose(swap["gain"],rogue["delta"])
            and row["dpsPerUnit"]>1.96*row["standardError"] and swap["gain"]>1.96*swap["standardError"],
            "Unconfirmed Book comparison")
    require(live["revision"]==NEW and live["domainExhausted"] and live["visited"]==int(live["domainSize"])
            and live["scored"]==len(rank["rows"])+1==9 and live["foreignGuestHTTP"]==404
            and best["id"]==rank["winner"]==live["bestDps"]["changes"][0]["item"]["id"]==13361
            and isclose(live["bestDps"]["dps"],best["dps"]), "Different Stratholme winner")


def audit(root,write=False):
    guardian(root)
    browser = read(root,"browser")
    require(len(browser["results"])==132 and all(r["passed"] for r in browser["results"])
            and all(sum(r["project"]==project for r in browser["results"])==33
                    for project in ("ru-390","ru-1440","en-390","en-1440")), "Missing browser cases")
    assets = [read(root,"bundle"),*read(root,"progress-bundles")]
    require(len(assets)==4 and all(r["status"]==200 and r["matchesImage"] for r in assets),
            "Wrong deployed progress assets")
    bank = root/"bank"
    require(bank_control(read(bank,"forever-bank-format"),read(bank,"forever-bank-dev"),
                         read(bank,"forever-bank-replay"),"3e8c0ec07c76c20a0ca36284ecfc42a236276aa2",NEW),
            "Different controlled bank import")
    retail = read(root,"retail-summary")
    require(set(retail)=={"public","mixed","full","aoe","execute","key10"}, "Missing Retail route")
    for mode,r in retail.items():
        s,c = r["settings"],r["coverage"]
        require(r["dps"]>=r["baseline"]>0 and 0<=r["costCopper"]<=10000*s.get("budgetGold",0)
                and len(set(r["slots"]))==len(r["slots"]) and set(r["slots"])<=set(s.get("selectedSlots",r["slots"]))
                and c["instancesChecked"]>0 and c["lootItemsChecked"]>0 and not c["unsupportedSources"]
                and c["simulations"]==c["cacheHits"]+c["executions"]>0, "Invalid Retail route "+mode)
        if mode in ("mixed","full"):
            require(r["enhancements"]=="applied","Missing enhancements")
    require(retail["full"]["settings"].get("mode")=="full" and retail["mixed"]["settings"].get("sources")=="combined"
            and retail["key10"]["settings"].get("mythicKeyLevel")==10
            and all(retail[key]["settings"].get("scenario")==key for key in ("aoe","execute")), "Wrong scenarios")
    before = read(root,"before")
    after, = read(root/"ui","forever-equipped-dev")
    old, new = before["native"],after["native"]
    require(before["revision"]==OLD and after["revision"]==NEW and before["bestDps"]==after["bestDps"]
            and after["foreignGuestHTTP"]==404 and after["domainExhausted"] and after["scored"]==5
            and new==read(root,"checked") and old["dps"]==new["dps"] and old["gain"]<0<new["gain"]
            and new["baseline"]==read(root,"circle")["dps"] and new["equippedItem"]==11808
            and new["onUseExcluded"] and new["unmodeledUtilitySpells"]==[17447], "Wrong equipped item")
    require(len(after["rows"])==4 and {(r["lang"],r["width"]) for r in after["rows"]}==
            set(product(("ru","en"),(390,1440))),"Missing browser controls")
    for r in after["rows"]:
        shot=root/"ui"/f'forever-equipped-circle-{r["lang"]}-{r["width"]}.png'
        require(not r["errors"] and not r["overflow"] and not r.get("clipped") and
                ("надетой" if r["lang"]=="ru" else "equipped") in r["utilityNote"]
                and shot.read_bytes().startswith(b"\x89PNG") and shot.stat().st_size>5000,"Missing on-use notice")
    guard=read(root,"forever-raid-guard")
    require(len(guard["refusals"])==18 and guard["createdByRefusals"]==0 and
            {j["source"] for j in guard["controls"]}=={"loot","combined"} and
            all(j["revision"]==NEW for j in guard["controls"]), "Unexpected raid result")
    coverage(root,{13353:["rogue-combat / off_hand / Human"]},write,items=924,placements=2472,previous=PREVIOUS)
