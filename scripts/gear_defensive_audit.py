"""Reconcile defensive comparisons with measured armor, damage and complete DEV pools."""
from collections import defaultdict

from gear_acceptance import SCREENS, confirmed
from gear_regen_audit import pinned, read, require
from gear_utility_audit import coverage
from gear_wind_audit import NEW as OLD, ENGINE

NEW = "0a206cf1597e211b25ceb94dc75ff3b18b5a0fb4"
PREVIOUS = (
    ("forever-coverage","acb3efc18217fd207ba38f8479f51e77c865950770a9fda3befd1be8637ff03c"),
    ("remaining","0bea7b756cd509f60668d3fa8cd46cf6ed8a4d45493d7554bd626a1bc3dbcdfa"),
)
HASHES = {
    "preview":"c694b1fc4db9a4906fcd4402d261e0b59fa3db63f65eb2dd7d32b4015b41bfca",
    "table":"4711b99fa05ad5b6e237602cdc040e74046954a36542231b99ba3ed9ad73c211",
    "separate":"15b9c78ac3609079b9588512f6a81520575ad5f511c69c00a92bbf2228bbdee8",
    "runtime":"877f1c84783daa3fe97b6068e6c4ee6dae256304f2714419ca328d21d0705ed2",
    "complete":"7f3e2fa758b033ecdc7f3dc7aa8501ba59f336b85a5d324e431b5ec1db8d2a9a",
    "channels":"49b13f9feddebe6e41e64ad964234a523a14634d175d3dd5e804be60e70ed2ad",
    "events":"34986b24341145b646914e97208910c1037df5746f336b3d3c196a00c7552170",
    "no-bonus":"a5e236bbf3a4cf29eb16e3b6c3017bc91a60e4e1f8d968570f2a19da110f633f",
    "proof":"a16737ca12a8a40304f97c6aa8d61716b7ab73403858d7c3493d736ce2eeb791",
}
ITEMS = {"ring":11669,"trinket":11810,"shoulders":13955,"wrist":18351}


def controls(root):
    for name,sha in HASHES.items():
        pinned(root/(name+".json"),sha)
    domain = defaultdict(list)
    table = {(s,i,k):(row,trial,result) for s,i,k,row,trial,result in read(root,"table")["rows"]}
    sample = read(root,"proof")["rows"]+read(root,"separate")["rows"]
    require(len(sample)==40 and len(table)==39 and len(read(root,"events"))==24, "Wrong defense matrix")
    stats = {(s,i,k):v for s,i,k,v in read(root,"runtime")}
    require(stats.keys()==table.keys(),"Unexpected runtime coverage")
    for r in sample:
        spec,ident,slot = r["spec"],r["id"],r["slot"]
        key = spec,ident,slot
        require(r["primary"]==r["stripped"] and r["after"]==r["diagnostic"]==r["injected"]
                and r["samples"]==r["nativeSamples"]==750,"Different defensive samples")
        if key==("paladin-retribution",18351,"wrist"):
            require(key not in table,"Self-damage control leaked")
            continue
        require(table[key]==(r["row"],r["trial"],r["after"]), "Different defensive projection")
        race = {"druid-balance":"Night Elf","shaman-elemental":"Dwarf"}.get(spec,"Human")
        domain[ident].append(f"{spec} / {slot} / {race}")
    for r in read(root,"channels"):
        if r["id"]==11669:
            armor = stats[r["spec"],11669,r["slot"]].get("armor",0)
            require(armor==(60 if r["bonus"] else 0),"Wrong Naglering armor")
    return domain


def audit(root,write=False):
    domain = controls(root)
    preview = read(root,"preview")
    require(preview==read(root,"replay") and preview.keys()==ITEMS.keys(),"Changed native replay")
    for key,ident in ITEMS.items():
        a,b = (read(root/phase,key) for phase in ("before","after"))
        case = read(root,"complete")["cases"][key]
        item, = [r for r in case["rows"] if r["id"]==ident]
        best = max(case["rows"],key=lambda r:r["dps"])
        change, = a["bestDps"]["changes"]
        native = preview[key]["native"]
        require(native["gain"]==native["standardError"]==0 and native["noIncomingMelee"]
                and list(native["changes"].values())==[ident],"False defensive gain")
        require(a["revision"]==OLD and a["engineRevision"]==ENGINE and a["mode"]=="full"
                and a["source"]=="loot" and a["domainExhausted"]
                and a["visited"]==int(a["domainSize"])==a["scored"]+int(key in ("ring","trinket"))
                and a["scored"]==1+len(case["rows"]) and a["simulationFights"]==750*a["scored"]
                and item["identicalFights"]==750 and item["dpsPerUnit"]==0 and item["npcs"]
                and confirmed(a["bestDps"],a["baselineDps"],0) and change["item"]=={"id":best["id"]}
                and abs(best["dps"]-a["bestDps"]["dps"])<1e-8 and b==a | dict(revision=NEW),
                "Incorrect defensive ranking")
    views(root,"forever-defensive","ring",NEW)
    coverage(root,domain,write,items=810,placements=2121,previous=PREVIOUS)


def views(root,prefix,case,revision):
    ui = read(root/"ui",prefix+"-dev")
    job = read(root/"after",case)
    require(ui["revision"]==revision and ui["engine"]==ENGINE and ui["native"]==job["native"]
            and ui["winner"]==job["bestDps"] and ui["baseline"]==job["baselineDps"]
            and len(ui["rows"])==4 and {(r["lang"],r["width"]) for r in ui["rows"]}==SCREENS,"Incomplete views")
    for r in ui["rows"]:
        shot = root/"ui"/f'{prefix}-{r["lang"]}-{r["width"]}.png'
        require("750" in r["text"] and not r["overflow"] and not r["errors"]
                and shot.read_bytes().startswith(b"\x89PNG") and shot.stat().st_size>10000,"Missing UI evidence")
