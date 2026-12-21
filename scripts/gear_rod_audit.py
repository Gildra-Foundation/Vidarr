"""Reconcile single-target mana probes, independent hand trials and DEV rankings."""
from collections import defaultdict
from itertools import product
import json

from gear_dispel_audit import NEW as OLD
from gear_regen_audit import pinned, read, require
from gear_terrace_audit import ENGINE
from gear_utility_audit import coverage

NEW = "dbf0f483483986d4515b71dd6740f4cac3e96a1c"
UPSTREAM = "9d41fb062cec6ed1998a20ab24d83f02e7c7772e"
PREVIOUS = (
    ("forever-coverage","209c69429767f675c2d44a49b70f1b5d95d819a66b95b36c75aa4429d1735993"),
    ("remaining","cad9773464d1b7c68e941eeca450f4bebb2498a355d1911ea28d4755a46ca13b"),
)
EVENTS = {"druid-balance":2910,"priest-shadow":1910,"shaman-elemental":2813,
          "paladin-retribution":453,"rogue-combat":0,"warrior-fury":0}
EFFECTS = {18321:1302191,273137:1291782,273827:1292598}
HASHES = {
    "table.json":"68cc4df47a36e01bb1f5405df80ba0302938e0778b06fc64972fafd77f314b44",
    "upstream.json":"e0f8fabda34af87e609a60dfd5da41962b1998b8db7eb7d10265599997b8a813",
    "release.json":"55cb53895bac22c932d592bc32c9ed08cccf7e7910b18bf4edadae31a19b4368",
    "isolated.json":"acbb08e52a3b707c93ef04be1fd1ed47ce510c4504c5fb57364d109df30ac633",
    "rogue-combat-hands.jsonl":"40a18685d9cf30a0f9b4ffa44e65ee2baa33b222903a07631c3e0d78b1a1d11e",
    "warrior-fury-hands.jsonl":"321763c0c75dc01edb1794c46c643062d92f30dffc0d899ddb3fdcf7264989bc",
}


def by_id(pool,i):
    row, = [r for r in pool["rows"] if r["id"]==i]
    return row


def verify_pool(root,key,after):
    pool = read(root/"complete",key)
    old = read(root/"before",key)
    spec,ident = key.rsplit("-",1)
    zone,index = {"18321":("dire-maul",14),"273827":("the-stockade",14),
                  "273137":("wailing-caverns",15)}[ident]
    require(old["locations"]==[zone] and old["slots"]==[index] and old["mode"]=="full"
            and pool["spec"]==spec and int(ident) in {r["id"] for r in pool["rows"]},"Wrong search")
    best = old["bestDps"]
    winner = max((r for r in pool["rows"] if r["dpsPerUnit"]>1.96*r["standardError"]),key=lambda r:r["dps"])
    swap, = best["changes"]
    require(old["revision"]==OLD and old["engineRevision"]==ENGINE and old["effectRevision"]==UPSTREAM
            and old["foreignGuestHTTP"]==404 and old["domainExhausted"] and old["scored"]==1+len(pool["rows"])
            and old["visited"]==int(old["domainSize"])==old["scored"]+len(pool["rejected"])
            and old["simulationFights"]==750*old["scored"] and old["baselineDps"]==pool["baseline"]
            and winner["id"]==pool["winner"]==swap["item"]["id"] and swap["oldItem"]=={}
            and abs(winner["dps"]-best["dps"])<1e-8 and abs(winner["dpsPerUnit"]-best["gain"])<1e-8
            and abs(winner["standardError"]-best["gainStandardError"])<1e-8,
            "Incomplete dungeon ranking "+key)
    require(swap["acquisition"]=="loot" and swap["sources"] and not best["copper"] and
            all(s["location"]==zone for s in swap["sources"]),"Unexpected source")
    if after:
        require(read(root/"after",key)==old|dict(revision=NEW),"Changed live ranking "+key)
    return pool


def controls(root,after=False):
    for name,sha in HASHES.items():
        pinned(root/name,sha)
    builds = []
    for mode in ("release","isolated","upstream"):
        meta = read(root,mode)
        rows = {r["spec"]:r for r in meta["rows"]}
        require(meta["revision"]==(UPSTREAM if mode=="upstream" else ENGINE)
                and set(rows)==set(EVENTS) and len(meta["rows"])==6,"Missing rod profile")
        builds.append(rows)
    preview = read(root,"preview")
    domain = defaultdict(list)
    table = []
    for spec,count in EVENTS.items():
        stock,isolated,upstream = [rows[spec] for rows in builds]
        key = spec+"-18321"
        pool = verify_pool(root,key,after)
        alt = read(root/"isolated-pool",spec)
        require(stock["request"]==isolated["request"]==upstream["request"]
                and stock["full"]==stock["plain"]==isolated["plain"]==by_id(pool,18321)["sha"]
                and isolated["full"]==by_id(alt,18321)["sha"]
                and upstream["mana"]["events"]==isolated["mana"]["events"]==count
                and isolated["mana"]["gain"]==48*count and abs(isolated["dpsPerUnit"])<=1.96*isolated["standardError"]
                and alt==pool|dict(rows=[by_id(alt,18321) if r["id"]==18321 else r for r in pool["rows"]])
                and by_id(alt,alt["winner"])["dps"]-by_id(alt,18321)["dps"]>9.82,"Rod effect drift")
        if count:
            continue
        for line in (root/(spec+"-hands.jsonl")).read_text().splitlines():
            r = json.loads(line)
            i = r["id"]
            key = f"{spec}-{i}"
            native = preview[key]
            require(r["spec"]==spec and r["primary"]==r["stripped"]==by_id(verify_pool(root,key,after),i)["sha"]
                    and r["after"]==r["observed"]==r["restored"] and r["attempts"]>0
                    and r["starts"]==native["iterations"]==750 and r["dps"]==native["dps"]
                    and native["changes"]=={r["slot"]:i} and native["unmodeledUtilitySpells"]==[EFFECTS[i]]
                    and not native.get("noMeleeAttacks") and bool(native.get("noIncomingMelee"))==(i==273827),
                    "Wrong non-mana replay")
            domain[i].append(f'{spec} / {r["slot"]} / Human')
            table.append([spec,i,r["item"],r["row"],r["trial"],r["after"]])
    require(table==read(root,"table")["rows"] and len(table)==len(preview)==6,"Different native cases")
    return domain


def audit(root,write=False):
    domain = controls(root,True)
    require(read(root,"preview")==read(root,"replay"),"Changed native replay")
    nine = read(root,"cross/forever-nine-dev")
    previous = read(root.parent/"forever-pair-dev/classes","forever-nine-dev")
    require(nine==[r|dict(revision=NEW) for r in previous] and sum(r["simulationFights"] for r in nine)==20250,
            "Changed class results")
    mixed = read(root,"cross/forever-mixed-dev")
    require(len(nine)==len({r["spec"].split("-")[0] for r in nine})==9 and
            all(r["revision"]==NEW and r["foreignGuestHTTP"]==404 and r["bestDps"]["changes"]
                for r in [*nine,mixed]) and all(r["domainExhausted"] for r in nine)
            and {r["acquisition"] for r in mixed["bestValue"]["changes"]}=={"loot","market"}
            and mixed["bestValue"]["copper"]>0,"Different mixed search or class checks")
    web, = read(root,"ui/forever-rod-dev")
    job = read(root,"after/rogue-combat-18321")
    require(web["foreignGuestHTTP"]==404 and all(web.get(k)==v for k,v in job.items()
            if k not in ("domainSize","visited","effectRevision")) and len(web["rows"])==4
            and {(r["lang"],r["width"]) for r in web["rows"]}==set(product(("en","ru"),(390,1440))),
            "Incomplete Dire Maul replay")
    for r in web["rows"]:
        shot = root/"ui"/f'forever-rod-prince-{r["lang"]}-{r["width"]}.png'
        require(not r["errors"] and not r["clipped"] and not r["overflow"] and "DPS · Δ" not in r["line"]
                and r["primaryError"].startswith("± ") and shot.read_bytes().startswith(b"\x89PNG")
                and shot.stat().st_size>10000,"Bad Dire Maul screenshot")
    coverage(root,domain,write,items=851,placements=2249,previous=PREVIOUS)
