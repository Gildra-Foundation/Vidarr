"""Rebase only the measured ForeverSims trials that retain Hand of Justice."""
from functools import lru_cache
import hashlib
import json
from pathlib import Path

from calibrate import digest
from native_regen import REVISIONS

ITEM = 11815
ITEM_HASH = "9387181a2ef87caf0ad0722785387e2e331afb26e170f56718f06d37e95f61c5"
PATCH = "5258af9c579fa3b6370d666b79b6b5756593746f88a078c8fbcf3405986566a1"
TABLE = Path(__file__).with_name("native-justice.json")
SHA256 = "f526b09ecb2e388a3b028912210351331e9d4bfca19c2872f8ad3456a0733a3b"


def validate(bundle, item, encounter):
    targets = encounter.get("targets")
    if (digest(item) != ITEM_HASH or not isinstance(targets, list) or len(targets) != 1
            or not isinstance(targets[0], dict) or targets[0].get("creatureFamily", 0) != 0
            or (bundle / "JUSTICE-REVISION").read_text().strip() != PATCH):
        raise ValueError("Unverified Hand of Justice control")


def decode(raw):
    if hashlib.sha256(raw).hexdigest() != SHA256:
        raise ValueError("Unexpected Hand of Justice measurements")
    table = json.loads(raw)
    if table["revisions"] != REVISIONS | {"patch": PATCH, "item": ITEM_HASH}:
        raise ValueError("Unexpected Hand of Justice revisions")
    return {(spec, ident, slot): record for spec, ident, slot, *record in table["rows"]}


@lru_cache(maxsize=1)
def measurements():
    return decode(TABLE.read_bytes())


def expected(spec, ident, slot, trial, previous):
    record = measurements().get((spec, ident, slot))
    if not record or record[:2] != [digest(trial), previous]:
        raise ValueError("Unverified Hand of Justice trial")
    return record[2]
