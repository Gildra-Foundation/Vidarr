"""Bind last-slot comparisons to measured preset equipment and source eligibility."""

import json
from pathlib import Path

from calibrate import digest
from inventory import FOREVERSIMS
from native_hands import translate
from variants import CATALOG_SHA256, Variant

ORC = "warrior-fury-orc-control"
HORDE_ROUTES = {9400: 6906, 9401: 6906, 9403: 6908}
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
        sources = book.drops.get(Variant(ident), ())
        if (
            spec != "warrior-fury"
            or player.faction != 2
            or engine != "spec"
            or change.get("acquisition", "loot") != "loot"
            or [(r["location"], r["npcId"]) for r in sources]
            != [("uldaman", HORDE_ROUTES[ident])]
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
    else:
        table = read_table(STANDARD_TABLE, STANDARD_HASH)
    slot = PLACEMENT_SLOTS[change["slot"]]
    if not any(row[:3] == [spec, ident, slot] for row in table["placements"]):
        raise ValueError("Unverified native placement")
    if table["controls"].get(spec) != [
        engine,
        profile["race"],
        [[k, v] for k, v in original.items()],
    ]:
        raise ValueError("Unexpected native profile")
    return spec, profile, original, table


def checked_row(table, catalog, engine, spec, slot, ident, native_id):
    row = translate(catalog, ident, engine, native_id)
    if (
        slot not in row["equipSlots"]
        or [spec, ident, slot, digest(row)] not in table["placements"]
    ):
        raise ValueError("Unverified native placement")
    return row
