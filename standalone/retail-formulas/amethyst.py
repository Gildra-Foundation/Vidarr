"""Static secondary-rating changes for same-color gem swaps, without DPS data."""

import json
from pathlib import Path
import sys
from equipped_reference import snapshot, REVISION, SLOTS

GEMS = (240900, 240896, 240898, 240902)
CACHE = Path("tests/amethyst.json")


def replace(line, gem):
    if gem not in GEMS:
        raise ValueError(gem)
    item, marker, mods = line.partition(",gem_id=")
    ids, comma, rest = mods.partition(",")
    return (
        item
        + marker
        + "/".join(str(gem) if v == "240900" else v for v in ids.split("/"))
        + comma
        + rest
    )


def sockets(profile):
    rows = (Path("../fury-poc/inputs") / (profile + ".simc")).read_text().splitlines()
    return [
        s for s in rows if s.partition("=")[0] in SLOTS and replace(s, GEMS[1]) != s
    ]


def extract(sim):
    changes = {}
    for profile in ("MID1", "MID2"):
        base = snapshot(sim, profile)["gear"]
        for gem in GEMS:
            overrides = [replace(s, gem) for s in sockets(profile)]
            gear = snapshot(sim, profile, overrides=overrides)["gear"]
            for line in overrides:
                slot, encoded = line.split("=", 1)
                a, b = base[slot], gear[slot]
                if (
                    b["encoded_item"] != encoded
                    or b["unknown_bonus_count"]
                    or b["gildra_metadata_version"] != 2
                ):
                    raise ValueError(line)
                count = a["encoded_item"].count("240900")
                diff = [
                    (y - x) / count
                    for x, y in zip(
                        a["gildra_applied_stats_v1"],
                        b["gildra_applied_stats_v1"],
                        strict=True,
                    )
                ]
                delta = diff[27:31]
                if (
                    len(diff) != 46
                    or any(diff[:27] + diff[31:])
                    or changes.setdefault(str(gem), delta) != delta
                ):
                    raise ValueError((slot, gem, diff))
    return dict(revision=REVISION, changes=changes)


def adjustments(profile):
    data = json.loads(CACHE.read_text())
    if data["revision"] != REVISION or set(data["changes"]) != set(map(str, GEMS)):
        raise ValueError("Stale gem cache")
    count = sum(s.count("240900") for s in sockets(profile))
    if not count:
        raise ValueError(profile)
    return {int(g): [v * count for v in delta] for g, delta in data["changes"].items()}


if __name__ == "__main__":
    CACHE.write_text(json.dumps(extract(sys.argv[1]), indent=2) + "\n")
