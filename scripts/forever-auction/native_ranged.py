"""Non-attacking ranged slot, restricted to demonstrated DPS presets."""
from market_stats import market_components
from native_armor import ARMOR, BONUS
from native_hands import ALLOWED, DAMAGE, with_damage
from variants import Variant


def stat_row(catalog, ident):
    item = catalog.items[ident]
    kind = item.get("rangedWeaponType")
    school = item.get("spellSchool")
    if (item["type"]!=14 or type(kind) is not int or kind not in (4,5)
            or {"weaponType","handType"}.intersection(item)
            or set(item)-ALLOWED-{"spellSchool"} or catalog.resolve({"id":ident})[0]!=Variant(ident)
            or (kind==5 and (type(school) is not int or not 1<=school<=6))
            or (kind==4 and "spellSchool" in item)):
        raise ValueError("Unsupported passive ranged item")
    scaling = item["scalingOptions"]["0"]
    if set(scaling)-DAMAGE-{"stats","ilvl","randPropPoints"}:
        raise ValueError("Additional ranged scaling effects")
    raw = catalog.raw_stats(Variant(ident))
    if BONUS in raw:
        amount = raw.pop(BONUS)
        if type(amount) is not int or amount<=0:
            raise ValueError("Invalid bonus armor")
        raw[ARMOR] = raw.get(ARMOR,0) + amount
    stats = market_components(raw, "spec")
    if not stats:
        raise ValueError("Missing ranged stats")
    row = dict(id=ident, name=item["name"], equipSlots=["ranged"], slot="Ranged",
               subclass="Wand" if kind==5 else "Thrown", stats=stats, effects=[])
    if kind==5:
        row["spellSchool"] = school
    return with_damage(row, item)
