"""Recognize isolated set pieces using the pinned WoWSims bonus definitions."""
import argparse
import hashlib
import json
from pathlib import Path
import re

from inventory import WOWSIMS, blob

SOURCE = "sim/common/forever/items_sets.go"
GENERATED = "sim/common/forever/item_sets_auto_gen.go"
# Only these three definitions have a reviewed loot and preset control.
GENERATED_NAMES = {"81":"The Postmaster", "162":"Embrace of the Viper", "520":"Ironweave Battlesuit"}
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
