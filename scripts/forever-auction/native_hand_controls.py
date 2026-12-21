"""Bind last-slot comparisons to measured preset equipment and source eligibility."""

import json
from copy import deepcopy
from pathlib import Path

from calibrate import digest
from inventory import FOREVERSIMS, WOWSIMS
from mob_placements import creature_type
from native_justice import PATCH as JUSTICE_PATCH
from native_armor import ARMOR, BONUS
from native_hands import translate
from native_ranged import stat_row
from variants import CATALOG_SHA256, MarketCatalog, Variant

EXPERTISE_TABLE = Path(__file__).with_name("native-expertise.json")
EXPERTISE_HASH = "34bbf0a6c2f35fb3ab05779e96ea4fc74ca1f054c9286882ca4b622ee435ac9b"
ORC = "warrior-fury-orc-control"
HORDE_ROUTES = {9400: 6906, 9401: 6906, 9403: 6908}
ARMOR_TABLE = Path(__file__).with_name("native-hand-armor.json")
ARMOR_HASH = "b35e7fb990db2e0b5f37dd7f1b2e72f10564932223f780b16db2ad44f3658fb7"
CREATURE_TABLE = Path(__file__).with_name("native-creature-slots.json")
CREATURE_HASH = "b09e8d4cef5d4616a3218b410bfd1b04b3d1ade67c083226031eacbf75e4cafa"
LOKSEY_TABLE = Path(__file__).with_name("native-loksey.json")
LOKSEY_HASH = "8c8d7922417a89f28b0aaf48df203fa0567924f043d35f6ece0e9b7c55afad2f"
RANGED_TABLE = Path(__file__).with_name("native-passive-ranged.json")
RANGED_HASH = "ce8df97fff025fb533ec5344a738020b3d4855014792e9dc0762ec9cc58544c6"
SILKSAND_TABLE = Path(__file__).with_name("native-silksand.json")
SILKSAND_HASH = "8df0071dc03951461a3ff87f2074e22d6f380092df382fe8d40e52c11ce8e73b"
STANDARD_TABLE = Path(__file__).with_name("native-hands.json")
STANDARD_HASH = "63119e424ea1dc18489928cbd8aa30ab448d58724a46fbedf1e216b68416d56f"
PLACEMENT_SLOTS = {"MainHand": "main_hand", "OffHand": "off_hand", "Ranged": "ranged"}
HORDE_TABLE = Path(__file__).with_name("native-horde.json")
HORDE_HASH = "e96789b07c97460a18945d30793bfa6e64835fe5bea267e5ec29fc558558673a"


def read_table(path, expected):
    try:
        table = json.loads(path.read_bytes())
        if (
            digest(table) == expected
            and table["native"] == FOREVERSIMS
            and table["catalog"] == CATALOG_SHA256
        ):
            return table
    except (OSError, ValueError, TypeError, KeyError):
        pass
    raise ValueError("Invalid native placement controls")


def expertise_table(table, spec, item, encounter):
    measured = read_table(EXPERTISE_TABLE, EXPERTISE_HASH)
    matches = [r for r in measured["rows"] if (r["spec"],r["id"])==(spec,item["id"])]
    if (len(matches)!=1 or measured["reference"]!=WOWSIMS or measured["patch"]!=JUSTICE_PATCH
            or measured["encounter"]!=digest(encounter)):
        raise ValueError("Unverified expertise placement")
    record, = matches
    if (record["item"]!=digest(item) or record["starts"]!=750 or record["attempts"]!=0
            or record["after"]!=record["restored"]):
        raise ValueError("Unverified expertise control")
    return table | {"placements":[[spec,item["id"],"main_hand",record["row"]]],"expertise":record}


def ranged_table(table, spec, ident, item):
    measured = read_table(RANGED_TABLE, RANGED_HASH)
    matches = [r for r in measured["rows"] if r[:2]==[spec, ident]]
    if (len(matches)!=1 or measured["reference"]!=WOWSIMS or digest(item)!=matches[0][2]):
        raise ValueError("Unverified passive ranged placement")
    _, _, item_hash, row, trial, result = matches[0]
    return table | {"placements":[[spec, ident, "ranged", row]], "rangedItem":item_hash,
                    "rangedTrial":trial, "rangedResult":result}


def loksey_table(table, spec, item, encounter):
    measured = read_table(LOKSEY_TABLE, LOKSEY_HASH)
    target = creature_type(encounter)
    matches = [r for r in measured["rows"] if (r["spec"],r["target"]) == (spec,target)]
    if (len(matches)!=1 or measured["reference"]!=WOWSIMS or measured["patch"]!=JUSTICE_PATCH
            or measured["item"]!=digest(item) or item["id"]!=274292):
        raise ValueError("Unverified Loksey target or placement")
    record, = matches
    return table | {"placements":[[spec,274292,"ranged",record["row"]]], "target":target,
                    "item":measured["item"], "loksey":record}


def silksand_table(table, spec, item):
    measured = read_table(SILKSAND_TABLE, SILKSAND_HASH)
    matches = [row for row in measured["rows"] if row[0] == spec]
    if len(matches) != 1 or measured["reference"] != WOWSIMS or digest(item) != measured["item"]:
        raise ValueError("Unverified Silksand Star placement")
    _, row, trial, result = matches[0]
    return table | {"placements": [[spec, 15964, "off_hand", row]], "heldItem": measured["item"],
                    "heldTrial": trial, "heldResult": result}


def armor_table(table, spec, ident, slot, item):
    measured = read_table(ARMOR_TABLE, ARMOR_HASH)
    matches = [row for row in measured["placements"] if row[:3] == [spec, ident, slot]]
    if (
        len(matches) != 1
        or measured["reference"] != WOWSIMS
        or measured["items"].get(str(ident)) != digest(item)
    ):
        raise ValueError("Unverified bonus armor placement")
    return table | {"placements": matches, "armorItem": digest(item)}


def conditional_table(table, spec, ident, slot, player):
    if not player:
        raise ValueError("Unverified native placement")
    item = player.catalog.items.get(ident)
    if not item or not item.get("mobTypes"):
        raise ValueError("Unverified native placement")
    measured = read_table(CREATURE_TABLE, CREATURE_HASH)
    target = creature_type(player.request["encounter"])
    if (
        target is None
        or measured["reference"] != WOWSIMS
        or measured["items"].get(str(ident)) != digest(item)
    ):
        raise ValueError("Unverified conditional item or target")
    matches = [
        [s, i, k, row]
        for s, i, k, t, row in measured["placements"]
        if (s, i, k, t) == (spec, ident, slot, target)
    ]
    if len(matches) != 1:
        raise ValueError("Unverified creature placement")
    return table | {"placements": matches, "target": target, "item": digest(item)}


def horde_profile(spec, engine, profile, player, book, change, boss):
    ident = change["item"]["id"]
    sources = book.drops.get(Variant(ident), ())
    if (
        spec != "warrior-fury"
        or player.faction != 2
        or engine != "spec"
        or change.get("acquisition", "loot") != "loot"
        or [(r["location"], r["npcId"]) for r in sources]
        != [("uldaman", boss)]
    ):
        raise ValueError("Unverified Horde source")
    table = read_table(HORDE_TABLE, HORDE_HASH)
    spec = ORC
    _, race, items = table["controls"][spec]
    profile = profile | {"race": race}
    original = dict(items)
    if race != "Orc" or any(
        i
        and (
            i not in player.catalog.items
            or player.catalog.items[i].get("factionRestriction", 0) not in (0, 2)
        )
        for i in original.values()
    ):
        raise ValueError("Incompatible Horde profile")
    return spec, profile, original, table


def bind(spec, engine, profile, original, player, book, swaps):
    """Select the secondary control before clearing intentionally empty slots."""
    last = [s for s in swaps if s["slot"] in PLACEMENT_SLOTS]
    if not last:
        return spec, profile, original, None
    if len(swaps) != 1:
        raise ValueError("Unverified native placement")
    (change,) = last
    ident = change["item"].get("id")
    if type(ident) is not int or set(change["item"]) != {"id"}:
        raise ValueError("Unverified native placement")
    if ident in HORDE_ROUTES:
        spec,profile,original,table = horde_profile(spec,engine,profile,player,book,change,HORDE_ROUTES[ident])
    else:
        table = read_table(STANDARD_TABLE, STANDARD_HASH)
    slot = PLACEMENT_SLOTS[change["slot"]]
    if not any(row[:3] == [spec, ident, slot] for row in table["placements"]):
        item = player.catalog.items.get(ident) if player else None
        if item and ident in (13163,280059) and slot=="main_hand":
            table = expertise_table(table,spec,item,player.request["encounter"])
        elif item and ident == 15964 and slot == "off_hand":
            table = silksand_table(table, spec, item)
        elif item and slot=="ranged" and item.get("rangedWeaponType") in (4,5):
            if original.get("ranged") or engine!="spec":
                raise ValueError("Unexpected passive ranged baseline")
            if ident == 274292:
                table = loksey_table(table,spec,item,player.request["encounter"])
            else:
                table = ranged_table(table,spec,ident,item)
        elif item and str(BONUS) in item.get("scalingOptions", {}).get("0", {}).get(
            "stats", {}
        ):
            table = armor_table(table, spec, ident, slot, item)
        else:
            table = conditional_table(table, spec, ident, slot, player)
    if table["controls"].get(spec) != [
        engine,
        profile["race"],
        [[k, v] for k, v in original.items()],
    ]:
        raise ValueError("Unexpected native profile")
    return spec, profile, original, table


def checked_row(table, catalog, engine, spec, slot, ident, native_id, *, target=None):
    if "expertise" in table:
        record = table["expertise"]
        item = deepcopy(catalog.items[ident])
        if (engine!="spec" or slot!="main_hand" or ident!=native_id or target is not None
                or digest(item)!=record["item"] or spec!=record["spec"]):
            raise ValueError("Different expertise item")
        # Only the secondary copy on a rotation with zero melee rolls.
        if item["scalingOptions"]["0"]["stats"].pop("21",None)!=record["rating"]:
            raise ValueError("Different expertise rating")
        catalog = MarketCatalog([item],[])
    elif "heldItem" in table:
        item = dict(catalog.items[ident])
        if (engine != "spec" or slot != "off_hand" or ident != 15964 or native_id != ident
                or target is not None or digest(item) != table["heldItem"]):
            raise ValueError("Different Silksand Star control")
        # WoWSims GetOHWeapon excludes this held item despite its speed field.
        # Only the verified secondary copy drops that field.
        item.pop("weaponSpeed")
        catalog = MarketCatalog([item], [])
    elif "armorItem" in table:
        item = deepcopy(catalog.items[ident])
        if (
            target is not None
            or "target" in table
            or digest(item) != table["armorItem"]
            or table["controls"][spec][0] != engine
        ):
            raise ValueError("Different armor control")
        stats = item["scalingOptions"]["0"]["stats"]
        bonus = stats.pop(str(BONUS))
        if type(bonus) is not int or bonus <= 0:
            raise ValueError("Invalid armor amount")
        stats[str(ARMOR)] = stats.get(str(ARMOR), 0) + bonus
        catalog = MarketCatalog([item], [])
    elif target is not None or "target" in table:
        item = deepcopy(catalog.items[ident])
        if (
            type(target) is not int
            or target != table.get("target")
            or digest(item) != table.get("item")
        ):
            raise ValueError("Different conditional placement")
        # Translate just this one verified variant. Keep the primary engine's
        # original item and the process-wide catalog untouched.
        conditions = item.pop("mobTypes")
        scaling = item["scalingOptions"]["0"]
        (bonus,) = scaling.pop("mobTypeStats")
        if conditions != bonus["mobTypes"]:
            raise ValueError("Different creature types")
        if target in conditions:
            stats = scaling.setdefault("stats", {})
            for field, amount in bonus["stats"].items():
                stats[field] = stats.get(field, 0) + amount
        catalog = MarketCatalog([item], [])
    if "loksey" in table:
        if (engine!="spec" or slot!="ranged" or native_id!=ident or ident!=274292
                or type(target) is not int or (spec,target)!=(table["loksey"]["spec"],table["loksey"]["target"])):
            raise ValueError("Different Loksey control")
        row = stat_row(catalog, ident)
    elif "rangedItem" in table:
        if (engine!="spec" or slot!="ranged" or native_id!=ident or target is not None
                or digest(catalog.items[ident])!=table["rangedItem"]):
            raise ValueError("Different passive ranged control")
        row = stat_row(catalog, ident)
    else:
        row = translate(catalog, ident, engine, native_id)
    if (
        slot not in row["equipSlots"]
        or [spec, ident, slot, digest(row)] not in table["placements"]
    ):
        raise ValueError("Unverified native placement")
    return row
