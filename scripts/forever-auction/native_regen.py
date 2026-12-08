"""Restrict passive HP5 projections to measured loss-free ForeverSims DPS trials."""
from functools import lru_cache
import hashlib
import json
from pathlib import Path

from calibrate import digest
from inventory import FOREVERSIMS, WOWSIMS
from variants import CATALOG_SHA256

TABLE = Path(__file__).with_name("native-regen.json")
SHA256 = "3abfd05f4c08d9da0df7863a957e893c279a34aa9e508f58a431dc386585dcba"
REVISIONS = dict(native=FOREVERSIMS, reference=WOWSIMS, catalog=CATALOG_SHA256)


def decode(raw):
    if hashlib.sha256(raw).hexdigest() != SHA256:
        raise ValueError("Unexpected health control table")
    table = json.loads(raw)
    if any(table[k] != v for k, v in REVISIONS.items()):
        raise ValueError("Unexpected health control revisions")
    return {(spec, ident, slot): record for spec, ident, slot, *record in table["rows"]}


@lru_cache(maxsize=1)
def measurements():
    return decode(TABLE.read_bytes())


def check(spec, ident, slot, item, trial):
    record = measurements().get((spec, ident, slot))
    if not record or type(ident) is not int or record[:2] != [digest(item), digest(trial)]:
        raise ValueError("Unverified health regeneration trial")
    return record[2], record[3]


def verify(actual, expected):
    if digest(actual) != expected:
        raise ValueError("Health control mismatch")
