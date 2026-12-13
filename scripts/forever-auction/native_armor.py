"""Restrict bonus armor conversion to measured ForeverSims preset placements."""
import hashlib
import json
from pathlib import Path

from inventory import FOREVERSIMS, WOWSIMS
from market_stats import INVENTORY
from variants import CATALOG_SHA256

# Sorted (preset, item, native slot, bonus armor) rows with independently
# matched native samples AND equal WoWSims bonus and base armor deltas.
DOMAIN = "f142ac4ab9b6e648b7b8fbe1b5764fcf6ad79ba2f2abe51387a68fd370213229"
FILE = Path(__file__).with_name("native-armor.json")
BONUS = INVENTORY["marketStatIndices"]["StatBonusArmor"]
ARMOR = INVENTORY["marketStatIndices"]["StatArmor"]


def reviewed(document):
    rows = document["placements"]
    digest = hashlib.sha256(json.dumps(rows, separators=(",",":")).encode()).hexdigest()
    if (digest!=DOMAIN or document["catalog"]!=CATALOG_SHA256 or
            document["native"]!=FOREVERSIMS or document["reference"]!=WOWSIMS):
        raise ValueError("Unverified bonus armor data")
    return frozenset(tuple(row) for row in rows)


def verified_stats(raw, engine, spec, ident, slot):
    """Leave other vectors untouched, including unsupported unscoped inputs."""
    if not raw.get(BONUS) or spec is None:
        return raw
    amount = raw[BONUS]
    if (type(amount) is not int or type(ident) is not int or
            engine!=("paladin" if spec=="paladin-retribution" else "spec") or
            (spec,ident,slot,amount) not in placements()):
        raise ValueError("Unverified bonus armor placement")
    converted = raw.copy()
    converted[ARMOR] = converted.get(ARMOR,0) + converted.pop(BONUS)
    return converted


def placements():
    # Keep a missing or unreviewed table local to the optional comparison.
    try:
        return reviewed(json.loads(FILE.read_bytes()))
    except (OSError,ValueError,TypeError,KeyError) as exc:
        raise ValueError("Invalid bonus armor controls") from exc
