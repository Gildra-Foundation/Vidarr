"""Inject every unregistered effect on both sides of a real DEV replacement."""

import json
import sys
from copy import deepcopy
from pathlib import Path

from verify_item_registry import checked_pair, selections


def verify(reports):
    doc = json.loads((reports / "item-registry.json").read_bytes())
    unknown = {r["id"] for r in doc["items"] if r["effects"] and not r["registered"]}
    results = selections(reports, unknown)
    if len(unknown) != 99 or any(doc[k] != results[k] for k in results):
        raise ValueError("Review selection evidence")
    mixed = json.loads((reports / "forever-mixed-dev.json").read_bytes())
    rejected = 0
    for mode in ("bestDps", "bestValue"):
        change = mixed[mode]["changes"][0]
        checked_pair(change, unknown)
        for side in ("oldItem", "item"):
            for ident in [*sorted(unknown), None, False, 0, "13515", -1, 13515.0]:
                copy = deepcopy(change)
                copy[side]["id"] = ident
                try:
                    checked_pair(copy, unknown)
                except ValueError:
                    rejected += 1
                else:
                    raise ValueError(f"Accepted {mode} {side} {ident}")
    print("PASS", rejected, "altered item IDs rejected")


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
