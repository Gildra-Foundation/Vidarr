"""Bind a parsed SimC Forever inventory to its matching WoWSims profile."""
from player_gear import Worn

SLOTS = ("HEAD","NECK","SHOULDER","BACK","CHEST","WRIST","HANDS","WAIST","LEGS","FEET",
         "FINGER_1","FINGER_2","TRINKET_1","TRINKET_2","MAIN_HAND","OFF_HAND","RANGED")


def inventory(data,player):
    if data is None:
        return [],0
    expected = {key:w.base for key,w in zip(SLOTS,player.original,strict=True) if w.base}
    if (not isinstance(data,dict) or data.get("edition")!="forever" or data.get("level")!=60 or
            not isinstance(data.get("name"),str) or not data["name"].strip() or
            data["name"].casefold()!=player.player.get("name","").casefold() or
            data.get("equipped")!=expected or not isinstance(data.get("bags"),list) or
            len(data["bags"])>512):
        raise ValueError("SimC and WoWSims character or equipment mismatch")
    skipped = data.get("skipped",0)
    if type(skipped) is not int or not 0<=skipped<=5000:
        raise ValueError("Invalid skipped count")
    items = []
    for row in data["bags"]:
        if (not isinstance(row,dict) or set(row)-{"id","slot","bonusIds","enchantId"} or
                type(row.get("id")) is not int or row.get("slot") not in SLOTS):
            skipped+=1
            continue
        variant,_ = player.catalog.resolve(dict(id=row["id"],bonus_lists=row.get("bonusIds",[])))
        if not variant:
            skipped+=1
            continue
        item = player.catalog.items[variant.base]
        worn = Worn.from_item(dict(variant.equipment(),enchant=row.get("enchantId",0)))
        positions = player.eligible_slots(item)
        slot = SLOTS.index(row["slot"])
        if (slot not in positions or (worn.enchant and not any(player.enchant_fits(e,item)
                for e in player.catalog.enchants.get(worn.enchant,())))):
            skipped+=1
            continue
        items.append(worn.proto())
    return items,skipped
