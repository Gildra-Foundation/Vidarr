"""Reconcile the second passive-item release without modifying historical coverage."""
import argparse
from pathlib import Path

from gear_regen_audit import key, pinned, read, require
from gear_utility_audit import NEW as OLD, comparison_domain, coverage, live

NEW = "50b18ebb1abeb6088267780977bef2bb0f72dd84"
PREVIOUS = (
    ("forever-coverage","bd3428c1536f6b0fcde16dfef20abb744615aac907ef4e40a6642f20714e3523"),
    ("remaining","d543051acb81db0cc4517219e7d85eb21c1c620e18188a00157fea44589ba582"),
)
SPELLS = {5192:1291987, 6321:1292121, 6323:1292142, 6693:1293199,
          13505:17625, 18463:1302345, 273824:1292581, 273842:1292683}
FILES = {
    "dungeon-review":"d9f710f935952f350026b1bfeb12bba4fe304f40324cce2d7cb16549dc534fc5",
    "item-review":"5c55b7aab9c48bf90eb18dc84e33cc5fe0a2adab25598f0399e0ccc8f9e6abc7",
    "a":"73fec3046010b75f2d50566dbf1f8baba939730c3927c3d3731555ed43c65e38",
    "b":"b9527ccd1211213788a3df262ef17d6d634abe48d54318b87ecd7c9237a2bbb7",
    "effects":"1252674f2bea9cc0add5406fcada2bb7256893271af1a9b98166d05054ec5306",
    "native-utility":"3456d373cea07caf31b59ffaf006a03c908c355ca0107b2de174d5281ec93a7a",
    "previous-native-utility":"a6df5462f0d65e5a5033ebca86d00ceb9b1eaeba12d9f69000b982d60d6cce2f",
    "placements-a":"304b46634a6370c35b98fab4b395f73246144f7dc3a6e114fd7c03e3eccfbb9b",
    "placements-b":"9c93179ed99f857ba7dcd1fc5c312fd1600828fe2fed7653827323f5e2e21dcb",
}


def measured(root):
    for name, sha in FILES.items():
        pinned(root/(name+".json"),sha)
    zones = read(root,"dungeon-review")
    items = read(root,"item-review")["rows"]
    require(len(zones)==len({z["slug"] for z in zones})==28 and
            sum(z["published"] for z in zones)==961 and
            not any(z["added"] or z["missing"] or z["changed"] for z in zones),
            "Different dungeon observations")
    require(len(items)==len({(i["slug"],i["id"],i["npcId"]) for i in items})==104 and
            len({i["id"] for i in items})==82 and not any(i["changed"] for i in items) and
            sum("neverff" in i["samples"] for i in items)==3 and
            sum(set(i["samples"])=={"recorder"} for i in items)==5,
            "Different per-item observations")
    table = read(root,"native-utility")
    old = read(root,"previous-native-utility")
    effects = read(root,"effects")
    require(effects["catalog"]==table["catalog"] and effects["revision"]==table["reference"],"Different catalog")
    chosen = [i for i in effects["items"] if i["id"] in SPELLS]
    require(len(chosen)==len(SPELLS) and {i["id"] for i in chosen}==set(SPELLS),"Missing effects")
    for item in chosen:
        effect, = item["effects"]
        require(item["registry"]=="Обработчик не зарегистрирован" and not effect["onUse"]
                and effect["id"]==SPELLS[item["id"]] and effect["rows"]
                and all(r["type"]==("E_APPLY_AREA_AURA_PARTY" if item["id"]==6323 else "E_APPLY_AURA")
                        for r in effect["rows"]), "Different passive effect")
    rows, skipped, checks = [], [], []
    for group in ("a","b"):
        doc = read(root,group)
        require(all(doc[k]==table[k]==old[k] for k in ("native","reference","catalog","encounter")), "Wrong engine")
        rows.extend(doc["rows"])
        skipped.extend(doc["skipped"])
        checks.extend(read(root,"placements-"+group))
    keys = set(map(key,rows))
    refused = {tuple(r[:3]) for r in skipped}
    require(len(keys)==len(rows)==67 and len(refused)==len(skipped)==6 and not keys&refused
            and {r["id"] for r in rows}==set(SPELLS) and len({r["spec"] for r in rows})==9,
            "Incomplete passive controls")
    require(all(r["samples"]==96 and r["nativeSamples"]==750 and r["primary"]==r["stripped"] and
                r["direct"]==r["probe"] and r["spell"]==SPELLS[r["id"]] and
                min(r["primaryDps"],r["nativeDps"])>0 for r in rows),"Different control")
    added = [[*key(r),r["item"],r["trial"],r["row"],r["direct"]] for r in rows]
    require(table["rows"]==sorted(old["rows"]+added),"Runtime table mismatch")
    scope = read(root,"scope")
    require(scope["allowed"]==[r[:3] for r in table["rows"]] and scope["denied"]==3942
            and scope["mutations"]==1890,"Wrong placement controls")
    require(set(map(key,checks))==keys and len(checks)==len(rows),"Missing comparison")
    return comparison_domain(checks,SPELLS,5)


def audit(root,write=False):
    coverage(root,measured(root),write,items=750,placements=1888,previous=PREVIOUS)
    live(root,old=OLD,new=NEW,web="d5ed2d346",no_gain=("gloves",),prefix="forever-utility-extra",
         preview="9690e9c77ac1964617ddd50f39ebf2aebf24c80f46d8c5f738b97a99b4861ebd")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--write",action="store_true")
    args = parser.parse_args()
    audit(args.folder,args.write)
    print("PASS 8 items, 67 placements, 7 DEV searches, 20 screenshots")
