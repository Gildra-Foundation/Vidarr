"""Reconcile stationary comparisons, effect isolation, independent searches and DEV evidence."""
import argparse
from collections import defaultdict
from itertools import product
from pathlib import Path

from gear_trueaim_audit import NEW as OLD
from gear_regen_audit import pinned, read, require
from gear_utility_audit import coverage

NEW = "eebca937d778bcfd9cf55eed2c35d3bfd7e6b173"
PREVIOUS = (
    ("forever-coverage","e82986e7f0e09a2f7d4c28026a94ba8db61dea5d336bceec72dadcd906c45196"),
    ("remaining","9c30a7a859b94888324d112b8a4ecb3848ac59a438424bf7f8ad13780c5083ac"),
)
HASHES = {
    "a":"bbfb081c6c6ee673c105c1920153e747be02df695fe87f895844f6f21af8a30e",
    "b":"767b7bf6da42ea993443cedf668a0ef9372bac53e83692b1ed2c1a5e74f82d81",
    "table":"03a857efcb2975865a1c2f3718c5f1d70a1b9056af0b619d906ae6a07e83c266",
    "preview":"94faa546dd35a761ba91363fe51b9d0376ed6e6edb0f6bc89d87b7ad969c6335",
    "complete":"2c3ccef2a165c7db6410f86a57ee7820fb4158f078c5d0dff53b53a4f01e82ba",
    "primary-stats":"56d73217e7eb948a20a0515ac0959742dab907e696a69f0fca5ccaed1cf7d368",
    "baseline":"8a78d60419e4be4d6c31dba9ecf5a37917e94dda1d76a5b5e4dd9b7729e74b34",
    "before/smelting":"514bfbf2067c61d1115b88c7850d1d4190cc6983fe5b47cdc404bb1cf14d2ee6",
    "before/revival":"ed39b77856eb1450cf8def92bfb9c54290ed27b469f28da177ca052855bc1331",
    "before/movement":"a35e3cda66dc66a02fb87167445dd0a1fe694ddaa4d644699fc19c401c2845ed",
    "before/threat":"eadc2c287c3e5d478162a8e37f97b7c58ac8d68082d8366c0f8281eb2b3faae6",
}
ITEMS = {"smelting":5199,"revival":7720,"movement":273084,"threat":18308}


def controls(root):
    domain = defaultdict(list)
    table = read(root,"table")
    records = []
    skipped = []
    for group in ("a","b"):
        data = read(root,group)
        require(all(data[k]==table[k] for k in ("native","reference","catalog","patch","encounter")),
                "Different build")
        skipped.extend(data["skipped"])
        for r in data["rows"]:
            require(r["sources"] and r["samples"]==r["nativeSamples"]==750 and r["primary"]==r["stripped"]
                    and r["after"]==r["diagnostic"]==r["injected"],"Different stationary scores")
            records.append([r[k] for k in ("spec","id","slot","item","row","trial","after")])
            domain[r["id"]].append(r["spec"]+" / "+r["slot"]+" / DPS без эффектов "+",".join(map(str,r["effects"])))
    require(sorted(records)==table["rows"] and len(records)==27 and len(skipped)==3
            and len({r[0] for r in records})==9 and set(domain)==set(ITEMS.values()),"Incomplete comparisons")
    return domain


def audit(root,write=False):
    for key,sha in HASHES.items():
        pinned(root/(key+".json"),sha)
    for phase in ("before","after","final"):
        snap = read(root,"smoke-"+phase)
        require(snap["origin"]=="https://dev.wowarcana.com" and snap["webImage"]=="wowarcana-dev-web:da4282ab9"
                and snap["foreverWorker"]==(OLD if phase=="before" else NEW) and snap["guestSaved"]==0
                and snap["unverifiedRaidRequest"]==400 and all(snap[k]=="healthy" for k in
                ("web","api","forever-market","simulation","postgres","edge")),"Wrong DEV release")
    domain = controls(root)
    proof = read(root,"preview")
    require(proof.keys()==ITEMS.keys() and proof==read(root,"replay"),"Different replay")
    baseline = read(root,"baseline")
    for tests in (read(root,"primary-stats"),baseline["smelting"]["tests"]):
        require(tests["spirit"]["scores"]==tests["all"]["scores"] and
                tests["stamina"]["identicalFights"]==tests["armor"]["identicalFights"]==750,"Wrong isolated stat")
    for key,case in read(root,"complete")["cases"].items():
        old,now = read(root,"before/"+key),read(root,"after/"+key)
        native = proof[key]["native"]
        control = baseline[key]
        require(control["empty"]==control["blank"] and control["samples"]==native["iterations"]==750 and
                abs(control["tests"]["all"]["dpsPerUnit"]-native["gain"])<1e-8 and
                list(native["changes"].values())==[ITEMS[key]],"Wrong native control")
        if key in ("smelting","revival"):
            require(old["native"]=={"unsupported":True} and case["winner"]==ITEMS[key],"Changed original")
            old["native"] = native
        best = now["bestDps"]
        change, = best["changes"]
        top = max(case["rows"],key=lambda x:x["dps"])
        require(old["revision"]==OLD and now==old | dict(revision=NEW)
                and now["visited"]==int(now["domainSize"])==now["scored"]==len(case["rows"])+1
                and now["domainExhausted"] and now["simulationFights"]==750*now["scored"]
                and proof[key]["winner"]==case["winner"]==top["id"] and change["item"]=={"id":top["id"]}
                and abs(top["dpsPerUnit"]-best["gain"])<1e-8 and abs(top["standardError"]-best["gainStandardError"])<1e-8,
                "Different search domain or ranking")
    for key,web in zip(("smelting","revival"),read(root,"ui/forever-stationary-dev"),strict=True):
        now = read(root,"after/"+key)
        require(web["foreignGuestHTTP"]==404 and web["spec"]==now["native"]["preset"] and (now["native"]["gain"]<0)==(key=="smelting")
                and all(web.get(k)==v for k,v in now.items() if k not in ("domainSize","visited"))
                and len(web["rows"])==4 and {(r["lang"],r["width"]) for r in web["rows"]}==
                set(product(("en","ru"),(390,1440))),"Incomplete browser replay")
        for r in web["rows"]:
            shot = root/"ui"/f'forever-stationary-{key}-{r["lang"]}-{r["width"]}.png'
            require(not r["errors"] and not r["clipped"] and not r["overflow"]
                    and shot.read_bytes().startswith(b"\x89PNG") and shot.stat().st_size>10000,"Bad UI evidence")
            require("DPS · Δ" in r["line"] and r["utilityNote"] and r["profileCaveat"] and r["primaryError"].startswith("± "),"Missing profile warning")
    coverage(root,domain,write,items=775,placements=1995,previous=PREVIOUS)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("--write",action="store_true")
    args=parser.parse_args()
    audit(args.root,args.write)
    print("PASS")
