"""Check activated defenses with no passive stats, and retest dungeon winners."""
from collections import defaultdict
from itertools import product

from gear_survival_audit import NEW as OLD, SPECS
from gear_regen_audit import pinned,read,require
from gear_utility_audit import coverage

NEW = "d78a4ee174d194c1bb23bed54fc46c964e3ecf43"
PREVIOUS = (
    ("forever-coverage","3ed0b2b7b751a1a7f3ab3850ded13813e1927b8a082542a948ad770301609da6"),
    ("remaining","aa03903b20c6828b9475213501a7fd3344ecd8f8518165864d2506024b84ea20"),
)
SPELLS = {13143:[17252],13164:[17275],280074:[1309551]}


def controls(root):
    pinned(root/"table.json","c622a3a8704f215ed1c2095df73a246e6266a3bd8cf7398eb91f2c01dbb44a00")
    table = read(root,"table")
    samples = []
    domain = defaultdict(list)
    preview = read(root,"preview")
    for spec in SPECS:
        profile = read(root/"profiles",spec)
        health = read(root/"health",spec)
        baseline = read(root,spec+"-base")
        require(not profile["skipped"] and len(health)==len(profile["rows"])==6 and len(baseline)==4,
                "Missing active-only trials")
        for r in profile["rows"]:
            i,slot = r["id"],r["slot"]
            require(r["spec"]==spec and r["samples"]==r["nativeSamples"]==750 and r["sources"]
                    and r["primary"]==r["stripped"] and r["after"]==r["diagnostic"]==r["injected"]
                    and r["effects"]==SPELLS[i],"Invalid active comparison")
            h, = [v for v in health if v[:2]==[i,slot]]
            require(h[2]==h[4]==750 and h[6:]==[True,True,r["primary"],r["after"]],"Health probe mismatch")
            if i!=280074:
                require([i,slot,r["primary"],r["primary"]] in baseline,"Missing empty reference")
            if h[3] or h[5]:
                require(spec=="warrior-fury","Unmeasured health event")
                continue
            key = f"{spec}-{i}-{slot}"
            native = preview[key]
            require(native["dps"]==r["nativeDps"] and native["changes"]=={slot:i} and native["emptySlots"]==[]
                    and native["noIncomingMelee"] and native["unmodeledUtilitySpells"]==SPELLS[i],
                    "Missing active limitations")
            if slot.endswith("2"):
                empty = preview[key+"-empty"]
                require(empty["emptySlots"]==[slot] and empty["dps"]==native["dps"] and
                        (empty["gain"]==empty["standardError"]==0 if i!=280074 else
                         empty["gain"]>1.96*empty["standardError"]),"Different vacant result")
            samples.append([spec,i,slot,r["item"],r["row"],r["trial"],r["after"]])
            domain[i].append(f"{spec} / {slot} / Human")
    require(sorted(samples)==table["rows"] and len(samples)==6 and len(preview)==9,"Changed active coverage")
    return domain


def smolderweb(root,domain):
    pinned(root/"eye/table.json","251135477b7a24922eee82bc49dc50d96bb3465e5fd8e8475c89b0698530dfef")
    preview = read(root/"eye","preview")
    rows = []
    for spec in SPECS:
        data = read(root/"eye/profiles",spec)
        require(not data["skipped"] and len(data["rows"])==2,"Missing dispel controls")
        for r in data["rows"]:
            key = f'{spec}-13213-{r["slot"]}'
            require(r["spec"]==spec and r["id"]==13213 and r["effects"]==[1308917]
                    and r["sources"]==[["blackrock-spire",10596]] and r["samples"]==r["nativeSamples"]==750
                    and r["primary"]==r["stripped"] and r["after"]==r["diagnostic"]==r["injected"]
                    and preview[key]["dps"]==r["nativeDps"] and preview[key]["unmodeledUtilitySpells"]==[1308917],
                    "Wrong dispel result")
            if r["slot"]=="trinket2":
                empty = preview[key+"-empty"]
                require(empty["dps"]==r["nativeDps"] and empty["emptySlots"]==["trinket2"] and
                        empty["gain"]>1.96*empty["standardError"],"Unexpected vacant gain")
            domain[13213].append(f'{spec} / {r["slot"]} / Human')
            rows.append([r[k] for k in ("spec","id","slot","item","row","trial","after")])
    require(sorted(rows)==read(root/"eye","table")["rows"] and len(preview)==6,"Wrong dispel coverage")


def rankings(root,after=False):
    for spec,i in product(SPECS,SPELLS):
        key = f"{spec}-{i}"
        old = read(root/"before",key)
        pool = read(root/"rank",key)
        best = old["bestDps"]
        expected = old|dict(revision=NEW)
        rows = {r["id"]:r for r in pool["rows"]}
        require(old["revision"]==OLD and old["foreignGuestHTTP"]==404 and old["slots"]==[11 if i==13143 else 13]
                and old["locations"]==["blackmaw-hold" if i==280074 else "blackrock-spire"]
                and old["domainExhausted"] and old["scored"]==len(rows)+1
                and old["visited"]==int(old["domainSize"])==len(rows)+2
                and old["simulationFights"]==750*old["scored"] and old["baselineDps"]==pool["baseline"]
                and len(pool["rejected"])==1 and i in rows,"Different active loot pool")
        swap, = best["changes"]
        winner = {13143:13098,13164:13213 if spec=="warrior-fury" else 22321,280074:280065}[i]
        require(pool["winner"]==swap["item"]["id"]==max(rows,key=lambda j:rows[j]["dps"])==winner
                and abs(best["gain"]-rows[winner]["dpsPerUnit"])<1e-8 and swap["oldItem"]=={}
                and best["gain"]>1.96*best["gainStandardError"] and
                (i==280074 or rows[i]["identicalFights"]==750),"Wrong active ranking")
        if winner==13213:
            require(old["native"]=={"unsupported":True},"Wrong initial dispel result")
            expected["native"] = read(root/"eye","preview")[spec+"-13213-trinket2-empty"]
        if after:
            require(read(root/"after",key)==expected,"Different live active ranking")


def audit(root,write=False):
    domain = controls(root)
    smolderweb(root,domain)
    rankings(root,True)
    for folder in (root,root/"eye"):
        require(read(folder,"preview")==read(folder,"replay"),"Different active replay")
    page, = read(root,"ui/forever-smolderweb-dev")
    job = read(root/"after","warrior-fury-13164")
    require(all(page.get(k)==v for k,v in job.items() if k not in ("domainSize","visited","effectRevision"))
            and len(page["rows"])==4 and {(r["lang"],r["width"]) for r in page["rows"]}
            ==set(product(("ru","en"),(390,1440))),"Missing browser result")
    for r in page["rows"]:
        shot = root/"ui"/f'forever-smolderweb-eye-{r["lang"]}-{r["width"]}.png'
        require(not r["errors"] and not r["clipped"] and not r["overflow"] and "DPS · Δ" in r["line"]
                and r["bosses"]==["Мать Дымная Паутина" if r["lang"]=="ru" else "Mother Smolderweb"]
                and shot.read_bytes().startswith(b"\x89PNG") and shot.stat().st_size>10000,
                "Bad dispel screenshot")
    coverage(root,domain,write,items=865,placements=2329,previous=PREVIOUS)
