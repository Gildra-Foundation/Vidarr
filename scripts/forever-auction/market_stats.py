"""Translate auction units into simultaneous permanent item inputs at level 60."""
from inventory import OUTPUT
import json
import math

INVENTORY = json.loads(OUTPUT.read_text())

# Each component belongs to the same item and has to change in the same fight.
# The shared engine adds meleeHit to rangedHit during character construction.
# It derives rangedCrit independently. Dedicated Paladin uses melee and spell
# channels and its own conversion from percent points to 0..1 probabilities.
RATING_INPUTS = {
    "StatHitRating": ("meleeHit", "spellHit"),
    "StatCritRating": ("meleeCrit", "spellCrit", "rangedCrit"),
    "StatBlockRating": ("block",), "StatParryRating": ("parry",),
    "StatDodgeRating": ("dodge",), "StatDefenseRating": ("defense",),
}
DIRECT_INPUTS = {
    "StatStrength": "strength", "StatAgility": "agility", "StatStamina": "stamina",
    "StatIntellect": "intellect", "StatSpirit": "spirit",
    "StatHealth": "health", "StatMana": "mana", "StatMP5": "mp5", "StatArmor": "armor",
    "StatBlockValue": "blockValue", "StatRangedAttackPower": "rangedAttackPower",
    "StatHealingPower": "healingPower",
    **{f"Stat{school}Damage": f"{school.lower()}Power"
       for school in ("Arcane", "Fire", "Frost", "Holy", "Nature", "Shadow")},
    **{f"Stat{school}Resistance": f"{school.lower()}Resistance"
       for school in ("Arcane", "Fire", "Frost", "Nature", "Shadow")},
}


def changes_for(stat, step, engine):
    if engine not in ("spec", "paladin"):
        raise ValueError(f"Unknown combat engine {engine}")
    if stat == "StatAttackPower":
        # WoWSims stores melee and ranged power independently. The shared
        # ForeverSims gear path already adds item attackPower to ranged power.
        return {"attackPower": step, "rangedAttackPower": -step} if engine == "spec" else {"attackPower": step}
    if stat == "StatSpellDamage":
        # Shared healing reads spellPower - spellDamageOnly + healingPower.
        return {"spellPower": step, "spellDamageOnly": step} if engine == "spec" else {"spellPower": step}
    if stat in RATING_INPUTS:
        points = step / INVENTORY["ratingPerUnit"][stat]
        return {key: points for key in RATING_INPUTS[stat] if engine != "paladin" or key != "rangedCrit"}
    if stat in DIRECT_INPUTS:
        return {DIRECT_INPUTS[stat]: step}
    if stat in INVENTORY["marketStatIndices"] or stat in INVENTORY["marketPseudoStatIndices"]:
        raise ValueError(f"{stat} has no verified market conversion for {engine}")
    if stat == "primary" or stat not in INVENTORY["engineInputStatKeys"]:
        raise ValueError(f"Unknown native stat {stat}")
    return {stat: step}


def market_components(raw, engine):
    """Expand only the item's permanent stat vector. Keep other item mechanics separate."""
    names = {index:name for name,index in INVENTORY["marketStatIndices"].items()}
    result = {}
    seen = set()
    for key, amount in raw.items():
        if type(key) is not int and not (isinstance(key, str) and key.isascii() and key.isdecimal()):
            raise ValueError(f"Invalid market stat index {key}")
        index = int(key)
        if index in seen or index not in names:
            raise ValueError(f"Unknown or repeated market stat index {key}")
        seen.add(index)
        if isinstance(amount, bool) or not isinstance(amount, (int,float)) or not math.isfinite(amount):
            raise ValueError(f"Invalid stat amount at index {key}")
        if amount:
            for field, value in changes_for(names[index], amount, engine).items():
                result[field] = result.get(field, 0) + value
    return {field: value for field, value in result.items() if value}
