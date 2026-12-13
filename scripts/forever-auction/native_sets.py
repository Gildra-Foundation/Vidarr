"""Recognize isolated set pieces using the pinned WoWSims bonus definitions."""
import argparse
import hashlib
import json
from pathlib import Path
import re

from calibrate import SLOTS, digest
from inventory import WOWSIMS, blob

SOURCE = "sim/common/forever/items_sets.go"
GENERATED = "sim/common/forever/item_sets_auto_gen.go"
# Each definition requires reviewed loot and preset controls.
GENERATED_NAMES = {"81":"The Postmaster", "162":"Embrace of the Viper", "520":"Ironweave Battlesuit",
                   "467":"The Highlander's Resolution","468":"The Highlander's Resolve"}
OUTPUT = Path(__file__).with_name("native-sets.json")


def definitions(source):
    sets = {}
    # Only literal named sets with explicit counts. Skip generated sets,
    # helper functions, incomplete definitions and ambiguous map entries.
    for body in re.findall(r"^var \w+ = core.NewItemSet\(core.ItemSet\{\n(.*?)^\}\)$",source,re.M|re.S):
        ident = re.findall(r"^\tID:\s+(\d+),",body,re.M)
        name = re.findall(r'^\tName:\s+"([^"\\]+)",',body,re.M)
        bonuses = re.findall(r"^\tBonuses: map\[int32\]core.ApplySetBonus\{\n(.*?)^\t\},",body,re.M|re.S)
        if not (len(ident)==len(name)==len(bonuses)==1):
            continue
        keys = [line.strip().split(":",1)[0] for line in bonuses[0].splitlines()
                if re.match(r"^\t\t[^\s}/]",line)]
        if not keys or not all(k.isdecimal() and int(k)>=2 for k in keys):
            continue
        if ident[0] in sets or len(keys)!=len(set(keys)):
            raise ValueError("Ambiguous native bonus thresholds")
        sets[ident[0]]=dict(name=name[0],modeledCounts=sorted(map(int,keys)))
    return dict(revision=WOWSIMS,path=SOURCE,sha256=hashlib.sha256(source.encode()).hexdigest(),sets=sets)


def include_generated(data,source):
    """Preserve unsupported thresholds as exclusions, never as implemented bonuses."""
    selected={}
    pattern=(r'^\tshared\.NewParsedItemSet\((\d+), "([^"\\]+)", \[\]proto\.ItemSlot\{[^}\n]+\}, '
             r'map\[int32\]\[\]int32\{\n(.*?)^\t\}\)$')
    for key,name,body in re.findall(pattern,source,re.M|re.S):
        if key not in GENERATED_NAMES:
            continue
        if key in data["sets"] or key in selected or name!=GENERATED_NAMES[key]:
            raise ValueError("Ambiguous generated set")
        modeled,unsupported=[],[]
        for line in body.splitlines():
            if not line.strip():
                continue
            row=re.fullmatch(r'\t\t(// )?([1-9]\d*): \{[1-9]\d*(?:, [1-9]\d*)*\},',line)
            if not row:
                if line.startswith("\t\t//") and not re.search(r':\s*\{',line):
                    continue
                raise ValueError(f"Unknown generated threshold {line!r}")
            count=int(row[2])
            if count<2 or count in modeled+unsupported:
                raise ValueError("Ambiguous or single-piece threshold")
            (unsupported if row[1] else modeled).append(count)
        if not modeled:
            raise ValueError("No modeled thresholds")
        selected[key]=dict(name=name,modeledCounts=sorted(modeled),unsupportedCounts=sorted(unsupported))
    if selected.keys()!=GENERATED_NAMES.keys():
        raise ValueError("Missing reviewed generated set")
    return data|dict(generated=dict(path=GENERATED,sha256=hashlib.sha256(source.encode()).hexdigest()),
                     sets=data["sets"]|selected)


def load():
    data=json.loads(OUTPUT.read_bytes())
    if data["revision"]!=WOWSIMS or data["path"]!=SOURCE or data["generated"]["path"]!=GENERATED:
        raise ValueError("Different source for set thresholds")
    return data["sets"]


# For these exact rows, the area modifier belongs to the four- or five-piece
# bonus in items_sets.go. The separate isolated() check still applies on both
# characters. Keep changed variants and multi-slot conversions out of scope.
AREA_PIECES = {
    271207: "c5dcbbf2b2fd28a0d2f6a9750626b2a9d640cdc36eae830281c5f8d9c47b31a8",
    271214: "9ecdbc8a3f6188db81c0f027fef436c1b582f78355fb24848c639c9142694639",
    275005: "e2c5dcf30fa3ae19d55be9f50f3dfa591ede22653ab394bf5b4dbf56f6d2d0b8",
    275006: "e6da5dae06bd81d32dbf1152a72c629d86242d33ff3c82c41fe490c631817b6a",
    276741: "7c181d2888cc5827e58ff56972e50e0ab641d37ea83081a0fabb9824717a5dfb",
}
_PLATE = {"paladin-retribution", "warrior-fury"}
_LEATHER = _PLATE | {"rogue-combat", "hunter-marksmanship", "shaman-elemental", "druid-balance"}
_CLOTH = _LEATHER | {"mage-fire", "priest-shadow", "warlock-destruction"}
_AREA_SPECS = {2133: _CLOTH, 2135: _PLATE, 2136: _LEATHER}


def area_piece(item, engine, spec, slot):
    expected = AREA_PIECES.get(item["id"])
    if not expected and not item.get("areaTypes"):
        return False
    if not expected or spec is None:
        raise ValueError("Conditional effect or set")
    if (digest(item) != expected or spec not in _AREA_SPECS[item["setId"]]
            or engine != ("paladin" if spec == "paladin-retribution" else "spec")
            or slot != list(SLOTS)[item["type"] - 1]):
        raise ValueError("Unverified area set placement")
    return True


def isolated(catalog, ident, equipped):
    item=catalog.items[ident]
    if not (item.get("setId") or item.get("setName")):
        return None
    key=item.get("setId")
    rule=RULES.get(str(key))
    if (type(key) is not int or not rule or item.get("setName")!=rule["name"]
            or not rule["modeledCounts"] or min(rule["modeledCounts"]+rule.get("unsupportedCounts",[]))<2 or not equipped):
        raise ValueError("Unverified set definition or equipment")
    members=[]
    for i in equipped:
        if not i:
            continue
        row=catalog.items.get(i)
        if not row:
            raise ValueError("Unknown equipped item")
        if row.get("setId")==key or row.get("setName")==rule["name"]:
            members.append(i)
    if members!=[ident]:
        raise ValueError("Set bonus cannot be excluded")
    return key


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wowsims",required=True)
    parser.add_argument("--write",action="store_true")
    args=parser.parse_args()
    evidence=include_generated(definitions(blob(args.wowsims,WOWSIMS,SOURCE)),blob(args.wowsims,WOWSIMS,GENERATED))
    if args.write:
        OUTPUT.write_text(json.dumps(evidence,indent=2,ensure_ascii=False)+"\n")
    if json.loads(OUTPUT.read_bytes())!=evidence or not evidence["sets"]:
        raise ValueError("Set definitions differ from pinned source")
    print(len(evidence["sets"]),"explicit set definitions")
else:
    RULES=load()
