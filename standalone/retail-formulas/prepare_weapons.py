"""Extract only static item metadata once, outside gear search."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile

WEAPONS = (
    "bellamys_final_judgement,id=249277,bonus_id=12806/13335",
    ",id=251117,ilevel=299",
)


def prepare(sim):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "gear.json"
        subprocess.run(
            [
                sim,
                "tests/rage.simc",
                f"main_hand={WEAPONS[0]}",
                f"off_hand={WEAPONS[1]}",
                "debug=0",
                "iterations=2",
                "max_time=1",
                f"json2={path}",
            ],
            stdout=subprocess.DEVNULL,
            check=True,
        )
        doc = json.loads(path.read_text())
    if doc["git_revision"] != "18428cd":
        raise ValueError("Unexpected SimC build")
    gear = doc["sim"]["players"][0]["gear"]
    result = []
    for slot, raw in zip(("main_hand", "off_hand"), WEAPONS):
        item = gear[slot]
        if (
            not item["gildra_no_item_effects"]
            or item["unknown_bonus_count"]
            or item["inventory_type"] != 17
        ):
            raise ValueError(slot)
        w = item["gildra_weapon"]
        result.append(
            dict(
                encoded=raw,
                id=item["id"],
                level=item["ilevel"],
                strength=item["gildra_applied_stats_v1"][0],
                dps=w["dps"],
                speed_ms=round(w["speedSeconds"] * 1000),
                average=(w["minDamage"] + w["maxDamage"]) / 2,
            )
        )
    return dict(revision=doc["git_revision"], weapons=result)


if __name__ == "__main__":
    print(json.dumps(prepare(sys.argv[1]), indent=2, allow_nan=False))
