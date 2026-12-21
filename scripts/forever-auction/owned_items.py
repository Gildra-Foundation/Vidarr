"""Bind a level-60 inventory to a custom WoWSims Forever profile."""
from player_gear import Worn

SLOTS = ("HEAD","NECK","SHOULDER","BACK","CHEST","WRIST","HANDS","WAIST","LEGS","FEET",
         "FINGER_1","FINGER_2","TRINKET_1","TRINKET_2","MAIN_HAND","OFF_HAND","RANGED")


BANK_FORMAT="wowarcana-bank-v1"


def bank_rows(data,player):
    """Match the exact worn instances before flattening two separate container ranges."""
    fields={"format","edition","level","name","realm","confirmed","equipped","bags","bank"}
    realm=data.get("realm")
    if (set(data)!=fields or data["confirmed"] is not True or type(data["level"]) is not int or data["level"]!=60
            or not isinstance(realm,str) or not realm.strip() or len(realm)>128 or not realm.isprintable()
            or any(value and (not isinstance(value,str) or value.casefold()!=realm.casefold())
                   for value in (player.player.get("realm"),player.player.get("server")))):
        raise ValueError("Confirm the Forever character and personal bank realm")
    equipped=data["equipped"]
    if (not isinstance(equipped,list) or len(equipped)!=len(SLOTS)
            or tuple(Worn.from_item(item) for item in equipped)!=player.original):
        raise ValueError("Bank equipment does not match all 17 WoWSims slots")
    bags,bank=data["bags"],data["bank"]
    if not isinstance(bags,list) or not isinstance(bank,list) or len(bags)+len(bank)>512:
        raise ValueError("Invalid Forever inventory size")
    copies=set()
    rows=[]
    for group,containers in ((bags,range(5)),(bank,range(6,15))):
        for row in group:
            if (not isinstance(row,dict) or set(row)!={"bag","slot","id","randomSuffix","enchant"}
                    or any(type(n) is not int or n<0 for n in row.values()) or not row["id"]
                    or row["bag"] not in containers or not 1<=row["slot"]<=512):
                raise ValueError("Invalid personal bank location or item")
            position=(row["bag"],row["slot"])
            if position in copies:
                raise ValueError("Repeated Forever inventory position")
            copies.add(position)
            rows.append(dict(id=row["id"],random_suffix=row["randomSuffix"],enchant=row["enchant"]))
    return rows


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
    personal=data.get("format")==BANK_FORMAT
    if personal:
        rows=bank_rows(data,player)
        skipped=0
    elif manual:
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
    import gear_core
    native = gear_core.library()
    inputs = []
    items = []
    for row in rows:
        if manual or personal:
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
        if native:
            if row["id"]<=0:
                skipped+=1
                continue
            inputs.append((row["id"],bonuses,enchant,None if manual or personal else SLOTS.index(row["slot"])))
            continue
        variant,_ = player.catalog.resolve(dict(id=row["id"],bonus_lists=bonuses))
        if not variant:
            skipped+=1
            continue
        item = player.catalog.items[variant.base]
        worn = Worn.from_item(dict(variant.equipment(),enchant=enchant))
        positions = player.eligible_slots(item)
        if (not positions or (not manual and not personal and SLOTS.index(row["slot"]) not in positions)
                or (worn.enchant and not any(player.enchant_fits(e,item)
                    for e in player.catalog.enchants.get(worn.enchant,())))):
            skipped+=1
            continue
        items.append(worn.proto())
    if native:
        accepted = gear_core.admit(player,inputs)
        items = [w.proto() for w in accepted]
        skipped += len(inputs)-len(items)
    return items,skipped
