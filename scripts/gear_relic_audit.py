"""Reconcile five empty-slot relic searches and independently sampled damage."""
from itertools import product

from gear_pair_audit import NEW as OLD, EFFECT
from gear_regen_audit import pinned, read, require
from gear_terrace_audit import ENGINE
from gear_utility_audit import coverage

NEW = "db03d65c04341099b89e744656885c57fe7b40b0"
PREVIOUS = (
    ("forever-coverage","51103c033cfbe46ef393cfacdd942286ad2c8e5c6373e66465eeb5c4659e0064"),
    ("remaining","35e3b119e8b497ec154122816f037a57c26e5a90bed5af1a8aa74e03bc7e82f9"),
)
HASHES = {
    "primary.json":"6846dfba3b08a247829a6f37a939f8f1e3274c16cdce0e6704bbaa4f676d0b09",
    "native.json":"3997bb938fdb40119dd94ea7606205f247f7c7947a9bdf091bdb1b7c3b1020ef",
    "shocks.json":"2c8b2bc231d31ef98f46776951c820a861b9a5f29ea3c639b7463e910e6bfb36",
    "table.json":"1dfa8fdba60a57b9fcda7e84199abe03476d07dee9d39d9bca950fbafb16c3fa",
}
RACE = {"shaman-elemental":"Dwarf","druid-balance":"Night Elf","paladin-retribution":"Human"}
ZONES = {22397:"blackrock-depths",23198:"stratholme",22400:"blackrock-depths",
         23201:"scholomance",22395:"blackrock-depths"}


def audit(root,write=False):
    for name,sha in HASHES.items():
        pinned(root/name,sha)
    baseline = read(root,"baseline")
    require(set(baseline)=={"druid-balance","hunter-marksmanship","mage-fire","paladin-retribution",
            "priest-shadow","rogue-combat","shaman-elemental","warlock-destruction","warrior-fury"}
            and all(len(r["before"])==64 and r["before"]==r["after"] for r in baseline.values()),
            "Changed native preset")
    domain = {}
    preview = read(root,"preview")
    require(preview==read(root,"replay") and len(preview)==5,"Different relic replay")
    native = {r["id"]:r for r in read(root,"native")}
    for r in read(root,"primary"):
        i = r["id"]
        spec = r["spec"]
        key = str(i)
        domain[i] = [f"{spec} / relic / {RACE[spec]}"]
        old,now = (read(root/step,key) for step in ("before","after"))
        demo = preview[key]
        require(old["revision"]==OLD and old["engineRevision"]==ENGINE and old["effectRevision"]==EFFECT
                and old["locations"]==[ZONES[i]] and old["slots"]==[16] and old["foreignGuestHTTP"]==404
                and old["source"]=="loot" and old["mode"]=="full" and old["domainExhausted"]
                and old["scored"]==old["visited"]==int(old["domainSize"])==2 and old["simulationFights"]==1500
                and demo["changes"]=={"relic":i} and demo["emptySlots"]==["relic"]
                and demo["iterations"]==750 and demo["preset"]==native[i]["spec"]==spec
                and abs(demo["gain"]-native[i]["dpsPerUnit"])<1e-8
                and abs(old["bestDps"]["gain"]-r["dpsPerUnit"])<1e-8,"Wrong relic control")
        expected = old | dict(revision=NEW)
        if i==22395:
            change, = old["bestDps"]["changes"]
            require(old["native"]=={"unsupported":True} and change["item"]=={"id":i}
                    and change["oldItem"]=={} and [s["npcId"] for s in change["sources"]]==[9938]
                    and demo["gain"]>3*demo["standardError"]>0 and r["dpsPerUnit"]>3*r["standardError"]>0,
                    "Unverified Totem of Rage")
            expected["native"] = demo
        else:
            require(r["identicalFights"]==native[i]["identicalFights"]==750 and old["bestDps"]["changes"]==[]
                    and "native" not in old and demo["gain"]==0,"Unexpected zero-gain upgrade")
        require(now==expected,"Changed primary result or native mismatch")
    shocks = read(root,"shocks")
    require(len(shocks)==750 and all(x[0]==x[2]==0 and abs(b-a-0.02*sum(x))<1e-8 and
            all(abs(w-1.02*v)<1e-8 for v,w in zip(x,y,strict=True)) for a,b,x,y in shocks),"Shock attribution")
    web, = read(root,"ui/forever-relic-dev")
    job = read(root,"after/22395")
    require(web["foreignGuestHTTP"]==404 and all(web.get(k)==v for k,v in job.items()
            if k not in ("domainSize","visited","effectRevision")) and len(web["rows"])==4
            and {(r["lang"],r["width"]) for r in web["rows"]}==set(product(("en","ru"),(390,1440))),
            "Incomplete relic browser replay")
    for r in web["rows"]:
        shot = root/"ui"/f'forever-relic-totem-{r["lang"]}-{r["width"]}.png'
        require(not r["errors"] and not r["clipped"] and not r["overflow"] and "DPS · Δ" in r["line"]
                and r["primaryError"].startswith("± ") and shot.read_bytes().startswith(b"\x89PNG")
                and shot.stat().st_size>10000,"Bad relic UI evidence")
    coverage(root,domain,write,items=844,placements=2195,previous=PREVIOUS)
