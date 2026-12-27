"""Apply verified Armory rating corrections to held Jade items."""

from .fury90_import import options
from .fury90_native import RATINGS
from .fury90_jade import evidence, PIECES, ARMORY

SUFFIX = dict(
    zip(
        ("STRENGTH", "STAMINA", *ARMORY),
        ("strint", "sta", "crit", "haste", "mastery", "vers"),
        strict=True,
    )
)


def armory_commands(items):
    """Apply to archived gear only, before any market slot replacements."""
    evidence(items)
    commands = {}
    for slot in PIECES:
        item = items[slot]
        stats = [
            (v["type"]["type"], v["value"])
            for v in item["stats"]
            if not v.get("is_negated")
        ]
        hybrid = [
            v["value"]
            for v in item["stats"]
            if v["type"]["type"] == "INTELLECT" and v.get("is_negated")
        ]
        values = dict(stats)
        if (
            len(stats) != 4
            or len(values) != 4
            or not {"STRENGTH", "STAMINA"} <= values.keys()
            or not values.keys() <= SUFFIX.keys()
            or hybrid != [values["STRENGTH"]]
            or any(type(v) is not int or v < 1 for v in values.values())
        ):
            raise ValueError("unverified Armory stats")
        encoded = "_".join(f"{n}{SUFFIX[key]}" for key, n in stats)
        commands[slot] = slot + "=" + options(slot, item) + ",stats=" + encoded
    return commands


def controls(items):
    bare = {}
    equivalent = {}
    for slot, (item_id, _, examples) in PIECES.items():
        item = items[slot]
        bare[slot] = f'{slot}=,id={item_id},ilevel={item["level"]["value"]}'
        equivalent[slot] = (
            slot + "=" + options(slot, item) + f",redirected_base_stats={examples[0]}"
        )
    return {
        "base": {},
        "fixed": armory_commands(items),
        "bare": bare,
        "equivalent": equivalent,
    }


def verify_changes(before, after, ratings, commands):
    if set(before) != set(after) or not PIECES.keys() <= before.keys():
        raise ValueError("unexpected slots")
    for slot, old in before.items():
        actual = after[slot]
        if slot not in PIECES:
            if old != actual:
                raise ValueError(f"unintended change in {slot}")
            continue
        vector = list(old["gildra_applied_stats_v1"])
        if len(vector) != 46 or vector[27:31] != ratings[slot]["simc"]:
            raise ValueError("unexpected base ratings")
        vector[27:31] = ratings[slot]["armory"]
        expected = {k: v for k, v in old.items() if k not in RATINGS}
        for k, rating in zip(RATINGS, vector[27:31], strict=True):
            if rating:
                expected[k] = rating
        expected["gildra_applied_stats_v1"] = vector
        expected["encoded_item"] = old["name"] + commands[slot].split("=", 1)[1]
        if actual != expected:
            raise ValueError(f"unverified {slot} correction")
