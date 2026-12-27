r"""Replay all 210 M66 lots carrying bonus 10382 against three LibBonusId builds.

Run from the Vidarr root in a virtualenv with local Git repositories for
https://github.com/TradeSkillMaster/LibBonusId and https://github.com/simulationcraft/simc.
Set LIB and SIMC to their respective paths. Only the preparation needs Git.

    python3 -m pip install cbor2==6.3.0 lupa==2.9
    inputs=$(mktemp -d)
    for rev in 146147b50ed1975f755eb0264c8264c766332161 \
               a9108461810c4c9638c0b96d65930d7c31ac15a3 \
               6e4bf9c6bc0b47c85f9a26d8d2b36e4b07ca129c
    do
        mkdir "$inputs/$rev"
        git -C "$LIB" archive "$rev" LibBonusId.lua Data.lua | tar -x -C "$inputs/$rev"
    done
    rev=18428cd3902412abc8ee274d19567d603e674e66
    git -C "$SIMC" show "$rev:engine/dbc/generated/item_scaling.inc" > "$inputs/item_scaling.inc"
    python3 -m standalone.retail_search.market_drop_check "$inputs" /tmp/drop.csv
    cmp /tmp/drop.csv docs/gildra-engine/market-drop-10382.csv

The independent addon runs its own DB2 rules. Compare its outputs with two
curves from SimC's generated tables, without running a simulation. This covers
explicit drop levels 68–79 within tuning caps and a zero offset. It cannot
verify game tooltips, missing drop levels (Blizzard preview 73 vs calculated
71), other scaling configurations, gear eligibility or DPS.
"""

import argparse
import base64
import csv
import gzip
import hashlib
import json
import math
from operator import itemgetter
from pathlib import Path
import re
import zlib

import cbor2
from lupa.lua54 import LuaRuntime

FIXTURES = Path(__file__).resolve().parents[2] / "apps/web/tests/auction/completion/fixtures"
SNAPSHOTS = ("eu-20261225-0622", "us-20261225-0018")
SCALING_SHA256 = "5794f2020d9252674fb9c31252ebc8f91fa4596542f2c7f41fef165a4bcb289e"
# SHA-256 of the concatenated LibBonusId.lua and Data.lua bytes.
BUILDS = (
    ("12.1.0.69587", "146147b50ed1975f755eb0264c8264c766332161",
     "116d8c36b494f988bff4fb655bfc74b35323e69d53f8c61daf1f43517aed9d92"),
    ("12.1.5.70783", "a9108461810c4c9638c0b96d65930d7c31ac15a3",
     "cb3c1d6285434cb60c5bfd628314b0e06c25c9cd4c920bdf32c0255bad3fd4b0"),
    ("12.1.7.71586", "6e4bf9c6bc0b47c85f9a26d8d2b36e4b07ca129c",
     "9c2af40e701b3fac6e4deee8b7a6c86d090976934b448ee7ddae577b3bb47290"),
)


def lots():
    realms = set()
    for snapshot in SNAPSHOTS:
        root = FIXTURES / snapshot
        for entry in json.loads((root / "manifest.json").read_bytes())["files"]:
            realm = entry["id"]
            if realm is None:  # Regional commodities.
                continue
            realms.add(realm)
            raw = gzip.decompress((root / f"{realm}.json.gz").read_bytes())
            if hashlib.sha256(raw).hexdigest() != entry["sha256"]:
                raise ValueError(f"snapshot mismatch for {realm}")
            for auction in json.loads(raw)["auctions"]:
                item = auction["item"]
                if 10382 not in item.get("bonus_lists", ()):
                    continue
                mods = {m["type"]: m["value"] for m in item["modifiers"]}
                if (len(item["modifiers"]) != 2 or mods.keys() != {9, 28}
                        or not 68 <= mods[9] <= 79):
                    raise ValueError(f"unexpected modifiers for {realm}/{auction['id']}")
                yield dict(
                    realm=realm, auction=auction["id"], item=item["id"],
                    context=item["context"], bonuses=item["bonus_lists"],
                    drop=mods[9], tuning=mods[28], copper=auction["buyout"],
                )
    if realms != {1403, 1925, 11, 127, 1151, 3676, 3693}:
        raise ValueError("unexpected set of M66 realms")


def replay(rows, inputs, build, revision, digest):
    root = inputs / revision
    code = (root / "LibBonusId.lua").read_bytes()
    data = (root / "Data.lua").read_bytes()
    if hashlib.sha256(code + data).hexdigest() != digest:
        raise ValueError(f"unexpected LibBonusId source or data for {build}")
    encoded = re.search(rb'local DATA = "([^"]+)"', data)[1]
    decoded = cbor2.loads(zlib.decompress(base64.b64decode(encoded), -15))
    if decoded["build"] != build:
        raise ValueError(f"unexpected Retail build for {revision}")

    # Provide only the WoW globals needed by CalculateItemLevelFromItemInfo.
    lua = LuaRuntime(register_eval=False, register_builtins=False)
    calculate = lua.execute("""
        local code, data = ...
        local lib = {}
        local env = {
            WOW_PROJECT_ID=1, WOW_PROJECT_CAMELOT=4,
            LibStub={NewLibrary=function() return lib end},
            tinsert=table.insert, tremove=table.remove, sort=table.sort,
            floor=math.floor, min=math.min, max=math.max, math=math,
            wipe=function(t) for k in pairs(t) do t[k]=nil end end,
            next=next, assert=assert, ipairs=ipairs, pairs=pairs, error=error, tostring=tostring
        }
        assert(load(code, "LibBonusId", "t", env))()
        lib.LoadData(data)
        return lib.CalculateItemLevelFromItemInfo
    """, code, lua.table_from(decoded, recursive=True))
    column = "tsm" + build.split(".")[-1]
    for row in rows:
        row[column] = calculate(
            row["item"], lua.table_from(row["bonuses"]), row["drop"], row["tuning"]
        )
    return column


def check(inputs, output):
    key = itemgetter("realm", "auction")
    rows = sorted(lots(), key=key)
    if len(rows) != 210 or len({key(row) for row in rows}) != 210:
        raise ValueError("expected 210 distinct M66 lots")
    columns = [replay(rows, inputs, *build) for build in BUILDS]

    source = (inputs / "item_scaling.inc").read_bytes()
    if hashlib.sha256(source).hexdigest() != SCALING_SHA256:
        raise ValueError("unexpected SimC scaling table")
    curves = {71408: {}, 92181: {}}
    for curve, x, y in re.findall(
        rb"\{\s*(71408|92181),\s*\d+,\s*(\d+)\.0+f,\s*(\d+)\.0+f,", source
    ):
        curves[int(curve)][int(x)] = int(y)
    # Every sampled drop is an exact knot of 71408. Its result lies within
    # one linear segment of the Midnight squish curve 92181.
    low, high = curves[92181][342], curves[92181][571]
    for row in rows:
        raw = curves[71408][row["drop"]]
        if not 342 <= raw <= 571:
            raise ValueError(f"out of range for squish segment: {raw}")
        level = math.floor(low + (raw - 342) * (high - low) / (571 - 342) + 0.5)
        levels = [row[column] for column in columns]
        if levels != [level] * len(BUILDS):
            raise ValueError(f"lot {key(row)}: LibBonusId {levels}, expected {level}")
        row["bonuses"] = "/".join(map(str, row["bonuses"]))
        row.update(raw_71408=raw, squished_92181=level)

    with output.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"{len(rows)} lots matched across {len(BUILDS)} LibBonusId builds")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("inputs", type=Path)
    parser.add_argument("output", type=Path)
    check(**vars(parser.parse_args()))
