"""Export the pinned WoWSims class, race, profession and weapon rules for the market worker."""
import argparse
import json
from pathlib import Path
import re

from inventory import WOWSIMS, blob

OUTPUT = Path(__file__).with_name("equipment-rules.json")


def export(checkout):
    source = lambda path: blob(checkout,WOWSIMS,path)
    constants = source("ui/sim/player/classes/capabilities_auto_gen.ts")
    proto = source("proto/common.proto")
    def enum(name):
        block = re.search(r"^enum "+name+r" \{(.*?)^\}",proto,re.S|re.M)[1]
        return {k:int(v) for k,v in re.findall(r"^\s*(\w+) = (\d+);",block,re.M)}
    def section(name):
        block = re.search(r"export const "+name+r"[^=]*= \{(.*?)\n\};",constants,re.S)[1]
        return dict(re.findall(r"\[Class\.(\w+)\]: \[(.*?)\],",block))
    classes = {}
    weapons = section("CLASS_WEAPON_TYPES")
    ranged = section("CLASS_RANGED_WEAPON_TYPES")
    races = section("CLASS_RACES")
    for cls,armor in section("CLASS_ARMOR_TYPES").items():
        classes[cls] = dict(id=enum("Class")[cls],
            armor=[enum("ArmorType")[k] for k in re.findall(r"ArmorType\.(\w+)",armor)],
            weapons={enum("WeaponType")[k]: v=="true" for k,v in re.findall(
                r"WeaponType\.(\w+), canUseTwoHand: (true|false)",weapons[cls])},
            ranged=[enum("RangedWeaponType")[k] for k in re.findall(r"RangedWeaponType\.(\w+)",ranged[cls])],
            races=re.findall(r"Race\.(\w+)",races[cls]))
    dual = re.search(r"export const SPEC_CAN_DUAL_WIELD.*?\(\[(.*?)\]\)",constants,re.S)[1]
    specs = {}
    for value in enum("Spec"):
        if value == "SpecUnknown":
            continue
        name = value.removeprefix("Spec")
        field = name[:1].lower()+name[1:]
        cls = next(c for c in classes if name.endswith(c[5:]))
        specs[field] = dict(className=cls,dualWield="Spec."+value+"," in dual)
    factions = {race:enum("Faction")[faction] for race,faction in re.findall(
        r"\[Race\.(\w+)\]: Faction\.(\w+)",source("ui/sim/proto/utils.ts"))}
    if len(classes)!=9 or len(specs)!=18 or len(factions)!=len(enum("Race")):
        raise ValueError("Incomplete class or race export")
    return dict(revision=WOWSIMS,classes=classes,specs=specs,factions=factions,races=enum("Race"),
                professions=enum("Profession"),slots=enum("ItemSlot"))


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout",type=Path)
    parser.add_argument("--check",action="store_true")
    args=parser.parse_args()
    text=json.dumps(export(args.checkout),indent=2,sort_keys=True)+"\n"
    if args.check:
        if OUTPUT.read_text()!=text:
            raise SystemExit("Equipment rules differ from the pinned upstream")
    else:
        OUTPUT.write_text(text)
