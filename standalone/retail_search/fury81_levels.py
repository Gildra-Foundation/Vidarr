"""Cross-check every potential higher-level host with the three M69 LibBonusId revisions."""

import json
from pathlib import Path
import sys
from .market_drop_check import BUILDS, replay
from .fury81_probe import changes


def check(folder, inputs):
    hosts = []
    with (folder / "metadata.jsonl").open() as source:
        for expected, row in zip(
            changes(folder / "raw.jsonl"), map(json.loads, source), strict=True
        ):
            if row["change"] != expected:
                raise ValueError("metadata order changed")
            v = row.get("item")
            if (
                not v
                or not (102 < v["ilevel"] <= 1000 and 0 <= v["required_level"] <= 81)
                or v["unknown_bonus_count"]
            ):
                continue
            mods = {m["type"]: m["value"] for m in expected["modifiers"]}
            hosts.append(
                dict(
                    item=expected["itemId"],
                    bonuses=expected["bonusIds"],
                    drop=mods.get(9),
                    tuning=mods.get(28),
                    change=expected,
                    level=v["ilevel"],
                )
            )
    columns = [replay(hosts, inputs, *build) for build in BUILDS]
    results = [
        dict(change=r["change"], levels=[r[col] for col in columns]) for r in hosts
    ]
    (folder / "levels.json").write_text(
        json.dumps(results, separators=(",", ":")) + "\n"
    )
    print(
        "checked",
        len(results),
        "agree",
        sum(
            r["levels"] == [v["level"]] * 3 for r, v in zip(results, hosts, strict=True)
        ),
    )


if __name__ == "__main__":
    check(*map(Path, sys.argv[1:]))
