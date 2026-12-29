"""Audit signed masks, 560 prepared views, measurement receipts and compiled edits."""

import csv
import gzip
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
DATA = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE
PREVIOUS = HERE.parent / "racial-haste-market"


def rows(path):
    with path.open() as stream:
        return list(csv.DictReader(stream))


def require(ok, label):
    if not ok:
        raise ValueError(label)


def index(path, count):
    items = rows(path)
    views = {(r["snapshot"], r["realm"], r["wearer"]): r for r in items}
    require(len(views) == len(items) == count, path)
    return views


def market():
    old = index(PREVIOUS / "views.csv", 504)
    data = index(DATA / "views.csv", 560)
    traces = index(DATA / "decisions.csv", 560)
    require(data.keys() == traces.keys(), "per-lot decision coverage")
    for k, control in index(HERE.parent / "party-intake/rows.csv", 42).items():
        require(traces[k]["sha256"] == control["sha256"], k)
    for k, r in old.items():
        require(data[k] == r, k)
    markets = {(s, j): int(v["rows"]) for (s, j, _), v in old.items()}
    require(len(markets) == 14 and sum(markets.values()) == 428022, "snapshot counts")
    expected = {
        (s, j, f"{race}{level}")
        for s, j in markets
        for level in (81, 90)
        for race in ("DarkIronDwarf", "MagharOrc")
    }
    require(data.keys() - old.keys() == expected, "new entries")
    for key, v in data.items():
        s, j, w = key
        require(int(v["rows"]) == markets[s, j] and w.endswith(v["level"]), key)
        require(
            traces[key]["rows"] == v["rows"]
            and len(bytes.fromhex(traces[key]["sha256"])) == 32,
            key,
        )
        offers = int(v["head"]) + int(v["chest"])
        require(
            0 < offers <= int(v["offers"])
            and offers + int(v["pairs"]) + 1 <= int(v["limit"]),
            key,
        )
        if key in expected:
            peer = ("Human" if w.startswith("Dark") else "Orc") + v["level"]
            require(v == dict(old[s, j, peer], wearer=w), (key, peer))
            require(traces[key]["sha256"] == traces[s, j, peer]["sha256"], key)
    print("14 markets, 428022 rows per identity and level, 504 unchanged, 56 added")
    print(
        "42 archived decision hashes matched, all 56 new hashes matched same-faction peers"
    )
    for race in ("DarkIronDwarf", "MagharOrc"):
        for level in (81, 90):
            relevant = [r for (_, _, w), r in data.items() if w == race + str(level)]
            require(
                len(relevant) == 14 and sum(int(r["rows"]) for r in relevant) == 428022,
                (race, level),
            )
            print(
                race,
                level,
                "max lots",
                max(int(r["head"]) + int(r["chest"]) for r in relevant),
                "max pairs",
                max(int(r["pairs"]) for r in relevant),
            )
    return markets


def masks(markets):
    names = {r["race"]: r for r in rows(HERE.parent / "racial-gaps/races.csv")}
    data = rows(DATA / "masks.csv")
    require(
        len(data) == len({(r["snapshot"], r["item"]) for r in data}) == 143, "masks"
    )
    require({r["snapshot"] for r in data} == {s for s, _ in markets}, "captures")
    pinned = json.loads(Path("captures.json").read_text())
    source = {}
    for snap, (_, _, digest) in pinned.items():
        path = (
            Path("../../apps/web/tests/auction/completion/fixtures")
            / snap
            / "requirements.json.gz"
        )
        raw = path.read_bytes()
        require(sha256(raw).hexdigest() == digest, path)
        records = json.loads(gzip.decompress(raw))
        require(records["versions"] == ["12.1.0.69587", "12.1.5.70783"], path)
        for item, (a, b) in records["items"].items():
            require(a and a == b, (snap, item))
            if tuple(a[1:3]) not in (("0", "0"), ("-1", "-1")):
                source[snap, item] = (a[1], a[2], int(a[9]) & 3)
    require(
        source
        == {
            (r["snapshot"], r["item"]): (r["low"], r["high"], int(r["side"]))
            for r in data
        },
        "raw restricted requirements",
    )
    require(
        Counter(r["wrong_slot"] for r in data) == {"true": 100, "false": 43}, "slots"
    )
    for name, compact, client, side, expected in [
        ("dark_iron_dwarf", 12, 34, "alliance", 12),
        ("maghar_orc", 14, 36, "horde", 31),
    ]:
        row = names[name]
        require(
            int(row["m70"]) == compact
            and int(row["client"]) == client
            and int(row["client_bit"]) == client - 1
            and int(row["client_word"]) == 0
            and row["faction"] == side,
            name,
        )
        matches = dropped = other_side_bits = 0
        for r in data:
            allowed = int(r["side"]) == (1 if side == "horde" else 2)
            bits = int(r["low"])
            require(bool(bits & (1 << (compact - 1))) == allowed, r)
            if r["wrong_slot"] == "false":
                alt = bool(bits & (1 << (client - 1)))
                matches += allowed
                dropped += allowed and not alt
                other_side_bits += alt and not allowed
        require(
            matches == expected and other_side_bits == (12 if side == "horde" else 0),
            name,
        )
        require(dropped == (expected if side == "horde" else 0), name)
        print(
            name,
            "eligible masks",
            matches,
            "lost with client ID",
            dropped,
            "other-side client bits",
            other_side_bits,
        )


def timing(markets):
    measurements = rows(DATA / "time.csv")
    schedule = [(i, n) for i in range(3) for n in ((40, 36) if i == 1 else (36, 40))]
    require(
        [(int(r["trial"]), int(r["views"])) for r in measurements] == schedule,
        "schedule",
    )
    for n, prefix in [(36, "previous-"), (40, "")]:
        file = DATA / (prefix + "allocations.csv")
        memory = rows(file)
        require(
            len(memory) == 14
            and {(r["capture"], r["realm"]) for r in memory} == markets.keys(),
            file,
        )
        for r in memory:
            require(
                int(r["payload"]) <= int(r["prepare_live"]) <= int(r["reserved"])
                and int(r["prepare_peak"]) <= int(r["scratch"])
                and int(r["catalog_peak"]) <= 32 << 20
                and int(r["catalog_live"]) <= 2 << 20,
                r,
            )
        sample = [r for r in measurements if int(r["views"]) == n]
        digest = sha256(file.read_bytes()).hexdigest()
        require(all(r["digest"] == digest for r in sample), "digest")
        limits = (DATA / (prefix + "limits.txt")).read_text().splitlines()
        for full, line in zip(("false", "true"), limits, strict=True):
            settings = dict(k.split("=") for k in line.split())
            require(
                settings["full"] == full
                and int(settings["shared"]) + int(settings["largest"])
                == int(settings["exact"])
                and int(settings["prepared"])
                == sum(int(r["reserved"]) for r in memory),
                settings,
            )
        wall = [float(r["wall_s"]) for r in sample]
        cpu = [float(r["user_s"]) + float(r["sys_s"]) for r in sample]
        rss = [int(r["rss_kib"]) / 1024 for r in sample]
        require(min(wall) > 0 and min(cpu) > 0 and min(rss) > 0, "measurement")
        print(
            n,
            "views, wall min/median/max",
            *(round(x, 4) for x in (min(wall), median(wall), max(wall))),
            "median CPU",
            round(median(cpu), 4),
            "peak MiB",
            round(max(rss), 3),
        )
        for k in ("prepare_live", "reserved"):
            print(k, "MiB", round(sum(int(r[k]) for r in memory) / 2**20, 3))
        print(
            "peak preparation MiB",
            round(max(int(r["prepare_peak"]) for r in memory) / 2**20, 3),
        )


def mutants():
    first, *cases, last = rows(DATA / "mutations.csv")
    require(first["status"] == last["status"] == "clean", "controls")
    require(len({r["case"] for r in cases}) == len(cases) == 13, "edits")
    for r in cases:
        require(
            r["tests"] == first["tests"] == last["tests"] == "5"
            and r["status"] == "killed"
            and r["exit"] == "101"
            and r["failed"],
            r,
        )
        if r["case"].endswith("_wire_client"):
            require(
                "both_levels_use_every_required_bit_and_the_right_faction"
                in r["failed"],
                r,
            )
    print("13 compiled mutants detected, two clean controls")


if __name__ == "__main__":
    markets = market()
    masks(markets)
    timing(markets)
    mutants()
