"""Reconcile isolated armor trials, unsupported transitions, independent searches and DEV evidence."""
import argparse
from collections import defaultdict
from itertools import product
from pathlib import Path

from gear_expertise_audit import NEW as OLD
from gear_regen_audit import pinned, read, require
from gear_utility_audit import coverage

NEW = "854530453240106e7df097669da7ef4bcb2775c1"
PREVIOUS = (
    ("forever-coverage","b82dc7a2c6a51773602987dc1c21c4f6d657aae53a3a545d76cf53c3c25b3a07"),
    ("remaining","d2a5a1bf63fbf1b139ef4dfb203879d94df4018f8bd47aa6b36b933eb32e430f"),
)
HASHES = {
    "primary":"e4c38226e190638e4e397310b18463a9840b5345adeea5616e9839eb852e0ece",
    "table":"3f29ab126a2247f003f696cd70bdea1242631bf1e91f2786c521a902e2659255",
    "slots":"94d78316bd8ebc7fddb949e4b1638780e7e29bc9d2f3fda9c52e9cd7c9de7a1f",
    "sets":"82172384b9d406e4a79bfe3b3481367854ab580219329ce90eeb21f5c7624d34",
    "complete":"3ac407778f24018b7482c93de2d03acc2fdbe9322afdcdfcc652a2b8c06b772c",
    "preview":"5862c3da682eff6584999ee2fea32e80d42b0de3ec01a52b18266a90d8bc03d0",
    "before/feet":"ce9c5067fadea54582291e376a7064b1e120a06bb5ebd80e48e1a4fd59b05923",
    "before/head":"85cc96f50d5f40f4948a5bf850adea1504486c8262fb28700fb39dd4c0c94919",
    "before/legs":"78950a20a44371497098acb36b1e1ded8f1241740eb06cf678a34cd7d6116725",
    "before/locklegs":"936da635769123f974d6667c537d5aab3951ae7a809a3f9783039d602d165e82",
    "before/lost4":"9c0bf413ab75bb37783deec4d105bc6e08704adec224f335a0da17f651105496",
    "before/magelegs":"e1b29e6366c50aa10c7d28ca9d4d907ddf8d9bd348e2a7769433c55396ff2160",
    "before/pair":"dcd032bdd2150bf264ed3f55d090f202ef6d4f7857545cf50809259080c7ced1",
    "before/wrist":"ae44bcda6849a3540d7d330251ca7ea0c51ac28b2a3afd6a70e64a0891cfb7ac",
}


def controls(root):
    domain = defaultdict(list)
    table = read(root,"table")
    require(table["primary"]==HASHES["primary"],"Different primary controls")
    for record,source,result in zip(table["rows"],read(root,"primary")["rows"],read(root,"slots"),strict=True):
        spec,ident,slot = (record[k] for k in ("spec","id","slot"))
        native = result["native"]
        require(all(record[k]==source[k] for k in ("spec","id","slot","item"))
                and source["ordinary"]==source["without"] and source["converted"]-source["ordinary"]==source["rating"]
                and source["full"]==source["removed"] and record["starts"]==750
                and record["direct"]==record["restored"] and record["scores"]==record["convertedScores"]
                and record["converted"]-record["armor"]==source["rating"]
                and native["changes"]=={slot:ident} and native["emptySlots"]==[slot] and native["preset"]==spec
                and native["iterations"]==750 and native["revision"]==table["native"] and result["rejectedPair"]
                and abs(native["dps"]-native["baseline"]-native["gain"])<1e-8,"Unexpected armor conversion")
        domain[ident].append(f"{spec} / {slot} / Ironweave")
    require(set(domain)=={22302,22303,22311,22313} and all(len(v)==3 for v in domain.values()),"Bad coverage")
    sets = read(root,"sets")
    require(len(sets)==7 and {(r["left"],r["right"]) for r in sets if r["missing"]}==
            {(3,4),(5,6),(1,4),(6,2)},"Unexpected missing threshold")
    return domain


def audit(root,write=False):
    for key,sha in HASHES.items():
        pinned(root/(key+".json"),sha)
    for phase in ("before","after","final"):
        snap = read(root,"smoke-"+phase)
        require(snap["origin"]=="https://dev.wowarcana.com" and snap["webImage"]=="wowarcana-dev-web:1649518e8"
                and snap["foreverWorker"]==(OLD if phase=="before" else NEW) and snap["guestSaved"]==0
                and snap["unverifiedRaidRequest"]==400 and all(snap[k]=="healthy" for k in
                ("web","api","forever-market","simulation","postgres","edge")),"Wrong DEV release")
    domain = controls(root)
    proof = read(root,"preview")
    require(len(proof)==8 and proof==read(root,"replay"),"Different replay")
    for key,case in read(root,"complete")["cases"].items():
        old,now = read(root,"before/"+key),read(root,"after/"+key)
        if key=="lost4":
            effect = now.get("setEffects",{})
            require(effect.get("bestDps")=={"unavailable":True} and all(v=={"unavailable":True} for v in effect.values()),
                    "Incomplete bonus displayed")
            old["setEffects"] = effect
        best = now["bestDps"]
        change, = best["changes"]
        top = max(case["rows"],key=lambda x:x["dps"])
        require(old["revision"]==OLD and now==old | dict(revision=NEW)
                and now["visited"]==int(now["domainSize"])==now["scored"]==len(case["rows"])+1
                and now["domainExhausted"] and now["simulationFights"]==750*now["scored"]
                and proof[key]["winner"]==case["winner"]==top["id"] and change["item"]=={"id":top["id"]}
                and abs(top["dpsPerUnit"]-best["gain"])<1e-8 and abs(top["standardError"]-best["gainStandardError"])<1e-8,
                "Different search domain or ranking")
    for key,web in zip(("lost4","wrist"),read(root,"ui/forever-ironweave-dev"),strict=True):
        now = read(root,"after/"+key)
        require(web["foreignGuestHTTP"]==404 and web["spec"]=="mage-fire"
                and all(web.get(k)==v for k,v in now.items() if k not in ("domainSize","visited"))
                and len(web["rows"])==4 and {(r["lang"],r["width"]) for r in web["rows"]}==
                set(product(("en","ru"),(390,1440))),"Incomplete browser replay")
        for r in web["rows"]:
            shot = root/"ui"/f'forever-ironweave-{key}-{r["lang"]}-{r["width"]}.png'
            require(not r["errors"] and not r["clipped"] and not r["overflow"]
                    and shot.read_bytes().startswith(b"\x89PNG") and shot.stat().st_size>10000,"Bad UI evidence")
            if key=="lost4":
                expected = "Вклад бонусов посчитать не удалось." if r["lang"]=="ru" else "Set bonus breakdown unavailable."
                require(r.get("setLines")==[expected] and "DPS · Δ" not in r["line"],"Missing set warning")
            else:
                require(not r.get("setLines") and "DPS · Δ" in r["line"] and r["profileCaveat"],"Wrong isolated result")
    coverage(root,domain,write,items=768,placements=1958,previous=PREVIOUS)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("--write",action="store_true")
    args=parser.parse_args()
    audit(args.root,args.write)
    print("PASS")
