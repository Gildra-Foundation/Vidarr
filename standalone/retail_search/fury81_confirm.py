"""Validate a standalone Thane finalist against the retained and replacement hosts."""

import json
from .fury81_probe import report_name


def validate(row, actual, base, metadata):
    if actual["consumes"] != base["consumes"]:
        raise ValueError("changed consumables")
    selected = {report_name(x["slot"]): x for x in row["parts"]}
    if (
        len(selected) != len(row["parts"])
        or not selected.keys() <= actual["gear"].keys()
    ):
        raise ValueError("missing slot")
    for slot, v in actual["gear"].items():
        if slot not in selected:
            if v != base["gear"][slot]:
                raise ValueError(f"unintended change in {slot}")
            continue
        x = selected[slot]
        probe = metadata[json.dumps(x["change"], sort_keys=True)]
        if (
            v["id"] != x["change"]["itemId"]
            or v["ilevel"] != x["level"]
            or any(
                v[k] != probe[k]
                for k in (
                    "id",
                    "ilevel",
                    "required_level",
                    "encoded_item",
                    "gildra_applied_stats_v1",
                    "item_class",
                    "item_subclass",
                    "inventory_type",
                    "unique_equipped",
                    "set_id",
                )
            )
        ):
            raise ValueError(f"incorrect applied variant in {slot}")
