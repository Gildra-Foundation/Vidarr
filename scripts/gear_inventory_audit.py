"""Audit the measured hand armor domain and DEV inventory replay without engines."""

import argparse
import json
from pathlib import Path

from gear_hand_audit import SCREENS, digest

SPECS = (
    "druid-balance",
    "paladin-retribution",
    "rogue-combat",
    "shaman-elemental",
    "warrior-fury",
)
TABLE_PROOF = "34ed3b2161c7f764c696bf88a8c3a46a14b03a2e3c8733293e2eda9c00080fe4"
MEASURED = "412def119e5c848597e090d1cd27f6ec2b8687667fecb13b7cb05438a3e693ff"
TABLE = "b35e7fb990db2e0b5f37dd7f1b2e72f10564932223f780b16db2ad44f3658fb7"
BASELINE = "a3728bca52aabbc13027dcdade5d94a1deee4c4e4906c8a0f796187e8e284c14"
REPLAY = "1d122052188b9e3107d1f67e074336a67f6b4e9ddf65c9f7694786374890fa60"


def armor_control(row):
    if "refused" in row:
        return (row["refused"] == "different armor contributions"
                and not any(k in row for k in ("direct", "probe", "diagnostic", "without")))
    return row["direct"] == row["probe"] == row["diagnostic"] != row["without"]


def measurements(first, second, table):
    if (
        digest(first) != MEASURED
        or first != second
        or digest(table) != TABLE
        # The shipped placement table retains its original proof. The current
        # simulator must independently reproduce exactly the same placements.
        or table["proof"] != TABLE_PROOF
        or len(first["rows"]) != 26
        or not all(armor_control(row) for row in first["rows"])
    ):
        return False
    expected = sorted(
        [row["spec"], row["id"], row["slot"], row["row"]]
        for row in first["rows"]
        if "refused" not in row
    )
    return (
        table["placements"] == expected
        and len(expected) == 17
        and len(table["items"]) == 6
    )


def inventory(before, after, offline, live, job, views, worker, root):
    if (
        digest(before) != BASELINE
        or digest(offline) != REPLAY
        or offline != live
        or len(after) != 5
    ):
        return False

    def main(row):
        return {k: v for k, v in row.items() if k not in ("revision", "native")}

    checks = {r["spec"]: r["native"] for r in live}
    for spec, old, new in zip(SPECS, before, after, strict=True):
        if (
            new["spec"] != spec
            or main(new) != main(old)
            or new["revision"] != worker
            or old["revision"] == worker
            or new.get("native") != checks[spec]
        ):
            return False
    if not (
        job["foreign"] == 404
        and job["resetOnEdit"]
        and job["resetOnUpload"]
        and job["rejected"]
        == {"name": 400, "confirmed": 400, "edition": 400, "export": 400}
        and all(
            job[k] == v
            for k, v in after[0].items()
            if k not in ("spec", "foreignGuestHTTP", "budgetCopper", "engine")
        )
        and len(views) == 4
        and {(r["lang"], r["width"]) for r in views} == SCREENS
    ):
        return False
    for view in views:
        if (
            view["errors"]
            or view["overflow"] != 0
            or view["item"] != 274432
            or view["native"] != checks["druid-balance"]["gain"]
            or not all(
                view[k] is True
                for k in (
                    "keyboard",
                    "icon",
                    "tooltip",
                    "manual",
                    "noBank",
                    "noFarming",
                )
            )
        ):
            return False
        for prefix in ("inventory-armor-", "inventory-armor-tip-"):
            path = root / "ui" / f"{prefix}{view['lang']}-{view['width']}.png"
            header = path.read_bytes()[:24]
            if (
                header[:8] != b"\x89PNG\r\n\x1a\n"
                or not 0 < int.from_bytes(header[16:20], "big") <= view["width"]
            ):
                return False
    return True


def inputs(read, worker, root):
    return [[read(f"{phase}/{s}") for s in SPECS] for phase in ("before", "after")] + [
        read("preview/inventory-replay"),
        read("after/inventory-replay"),
        read("ui/inventory-armor-dev"),
        read("ui/inventory-armor-ui"),
        worker,
        root,
    ]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    folder = parser.parse_args().root

    def load(name):
        return json.loads((folder / (name + ".json")).read_bytes())

    if not measurements(
        load("final/hand-armor"), load("repeat/hand-armor"), load("native-hand-armor")
    ):
        raise SystemExit("Unverified armor domain")
    if not inventory(*inputs(load, load("dev-smoke")["foreverWorker"], folder)):
        raise SystemExit("Unverified inventory results")
    print("PASS 17 armor placements, 5 inventory searches, 4 views")
