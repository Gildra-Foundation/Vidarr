"""Canonical ring slot names and fields for finalist reconstruction."""

from pathlib import Path

ROOT = Path(__file__).parents[1] / "retail-formulas/tests"
SLOTS = {"FINGER_1": "finger1", "FINGER_2": "finger2"}
# Checked unique rings in the pinned Live tables. Other items require catalog resolution.
RINGS = {
    268252: "apex_brutes_claw_ring",
    273792: "band_of_the_amani_warlord",
    268249: "vile_alchemists_band",
}
FIELDS = "id name inventory_type item_class item_subclass unique_equipped required_level required_profession_id unknown_bonus_count ilevel socket_colors encoded_item".split()


def encode(offer):
    if offer["contextId"] or offer["modifiers"] or offer["itemId"] not in RINGS:
        raise ValueError("Unverified ring variant")
    value = f'{RINGS[offer["itemId"]]},id={offer["itemId"]}'
    if offer["bonusIds"]:
        value += ",bonus_id=" + "/".join(map(str, offer["bonusIds"]))
    return value
