"""Bind a level-60 inventory to a custom WoWSims Forever profile."""
from player_gear import Worn

SLOTS = ("HEAD","NECK","SHOULDER","BACK","CHEST","WRIST","HANDS","WAIST","LEGS","FEET",
         "FINGER_1","FINGER_2","TRINKET_1","TRINKET_2","MAIN_HAND","OFF_HAND","RANGED")


def inventory(data,player):
    if data is None:
        return [],0
    if (not isinstance(data,dict) or data.get("edition")!="forever" or
            not isinstance(data.get("name"),str) or not data["name"].strip() or
            data["name"].casefold()!=player.player.get("name","").casefold()):
        raise ValueError("Inventory and WoWSims character mismatch")
    # Exporter's bag document has no character, level, slot or realm. Never infer
    # a verified identity or invent equipped slots from the selected profile.
    manual = data.get("format")=="wowsims-bags"
    if manual:
        export=data.get("export")
        if (set(data)!={"format","edition","name","confirmed","export"} or data["confirmed"] is not True
                or not isinstance(export,dict) or set(export)!={"items"}):
            raise ValueError("Confirm the Forever bag export for this profile")
        rows=export["items"]
        skipped=0
    else:
        expected = {key:w.base for key,w in zip(SLOTS,player.original,strict=True) if w.base}
        if "format" in data or data.get("level")!=60 or data.get("equipped")!=expected:
            raise ValueError("SimC and WoWSims character or equipment mismatch")
        rows=data.get("bags")
        skipped=data.get("skipped",0)
    if not isinstance(rows,list) or len(rows)>512 or (manual and not rows):
        raise ValueError("Invalid bag export")
    if type(skipped) is not int or not 0<=skipped<=5000:
        raise ValueError("Invalid skipped count")
    items = []
    for row in rows:
        if manual:
            if (not isinstance(row,dict) or set(row)-{"id","random_suffix","enchant"} or
                    any(type(value) is not int or value<0 for value in row.values()) or not row.get("id")):
                raise ValueError("Invalid Forever bag item")
            suffix=row.get("random_suffix",0)
            bonuses=[suffix] if suffix else []
            enchant=row.get("enchant",0)
        else:
            if (not isinstance(row,dict) or set(row)-{"id","slot","bonusIds","enchantId"} or
                    type(row.get("id")) is not int or row.get("slot") not in SLOTS):
                skipped+=1
                continue
            bonuses=row.get("bonusIds",[])
            enchant=row.get("enchantId",0)
        variant,_ = player.catalog.resolve(dict(id=row["id"],bonus_lists=bonuses))
        if not variant:
            skipped+=1
            continue
        item = player.catalog.items[variant.base]
        worn = Worn.from_item(dict(variant.equipment(),enchant=enchant))
        positions = player.eligible_slots(item)
        if (not positions or (not manual and SLOTS.index(row["slot"]) not in positions)
                or (worn.enchant and not any(player.enchant_fits(e,item)
                    for e in player.catalog.enchants.get(worn.enchant,())))):
            skipped+=1
            continue
        items.append(worn.proto())
    return items,skipped
