"""Count each auction once across reasons and once per compatible slot separately."""

from collections import Counter
import csv
import sys
from pathlib import Path
from coverage import check_run, require, SLOTS
from collect import CASES

HERE = Path(__file__).resolve().parent


def inventory(rows):
    reasons = sorted(set(k for r in rows for k in r["audit"]["audit"]["reasons"]))
    output = csv.writer(sys.stdout, lineterminator="\n")
    output.writerow(
        [
            "race",
            "level",
            "rows",
            "plain",
            "selected",
            "selected_pct",
            *("plain_" + s for s in SLOTS),
            *reasons,
        ]
    )
    for i, case in enumerate(CASES):
        count = Counter()
        slots = Counter()
        for row in rows[i :: len(CASES)]:
            k = row["audit"]["audit"]
            require(row["actor"]["profile_sha256"] == case["sha256"], case["profile"])
            require(
                len(SLOTS) == len(k["eligible"]) == len(k["ordinary"]) == 16
                and all(0 <= a <= b for a, b in zip(k["ordinary"], k["eligible"])),
                case["profile"],
            )
            values = dict(zip(SLOTS, k["ordinary"]))
            # Weapons may admit only the main hand. Rings and trinkets
            # have two eligible slots and consume only one physical lot.
            require(
                values["finger1"] == values["finger2"]
                and values["trinket1"] == values["trinket2"]
                and values["off_hand"] <= values["main_hand"],
                case["profile"],
            )
            require(sum(k["reasons"].values()) == row["audit"]["rows"], case["profile"])
            count.update(k["reasons"])
            slots.update(values)
        selected = count["head"] + count["chest"]
        plain = selected + count["ordinary_outside_pair"]
        require(
            count.total() == 428022
            and selected == slots["head"] + slots["chest"]
            and 0 < selected < plain,
            case["profile"],
        )
        output.writerow(
            [
                case["race"],
                case["level"],
                count.total(),
                plain,
                selected,
                round(100 * selected / plain, 4),
                *(slots[n] for n in SLOTS),
                *(count[n] for n in reasons),
            ]
        )


if __name__ == "__main__":
    inventory(check_run(HERE / "coverage"))
