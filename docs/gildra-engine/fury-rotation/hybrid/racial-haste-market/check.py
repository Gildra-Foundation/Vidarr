"""Cross-check all per-view rows, memory reservations and direct mutation evidence."""

import csv
from hashlib import sha256
from statistics import median
from pathlib import Path
import sys

BASE = Path(__file__).resolve().parent.parent
CURRENT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent


def read(path):
    with path.open() as stream:
        return list(csv.DictReader(stream))


def require(valid, key):
    if not valid:
        raise ValueError(key)


def index(path, count):
    rows = read(path)
    views = {(r["snapshot"], r["realm"], r["wearer"]): r for r in rows}
    require(len(views) == len(rows) == count, path)
    return views


def market():
    old = index(BASE / "gnome-market/views.csv", 448)
    data = index(CURRENT / "views.csv", 504)
    for k, r in old.items():
        require(data[k] == r, k)
    markets = {(s, j): int(v["rows"]) for (s, j, _), v in old.items()}
    require(len(markets) == 14 and sum(markets.values()) == 428022, "snapshot counts")
    expected = {
        (s, j, f"{race}{level}")
        for s, j in markets
        for level in (81, 90)
        for race in ("Orc", "Troll")
    }
    require(data.keys() - old.keys() == expected, "new entries")
    races = {r["race"]: r for r in read(BASE / "racial-gaps/races.csv")}
    for name, i in [("orc", 2), ("troll", 8)]:
        row = races[name]
        require(
            int(row["m70"]) == int(row["client"]) == i
            and int(row["client_bit"]) == i - 1
            and row["faction"] == "horde",
            name,
        )
    for key, v in data.items():
        s, j, w = key
        require(int(v["rows"]) == markets[s, j] and w.endswith(v["level"]), key)
        offers = int(v["head"]) + int(v["chest"])
        require(
            0 < offers <= int(v["offers"])
            and offers + int(v["pairs"]) + 1 <= int(v["limit"]),
            key,
        )
    print(
        "14 markets, 428022 rows per identity and level, 448 previous views unchanged, 56 added"
    )
    for race in ("Orc", "Troll"):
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
    memory = read(CURRENT / "allocations.csv")
    require(
        len(memory) == 14
        and {(r["capture"], r["realm"]) for r in memory} == markets.keys(),
        "allocations",
    )
    for r in memory:
        require(
            int(r["payload"]) <= int(r["prepare_live"]) <= int(r["reserved"])
            and int(r["prepare_peak"]) <= int(r["scratch"])
            and int(r["catalog_peak"]) <= 32 << 20
            and int(r["catalog_live"]) <= 2 << 20,
            r,
        )
    for k in ("prepare_live", "reserved"):
        print(k, "MiB", round(sum(int(r[k]) for r in memory) / 2**20, 3))
    print(
        "largest incremental preparation peak MiB",
        round(max(int(r["prepare_peak"]) for r in memory) / 2**20, 3),
    )


def timing():
    rows = read(CURRENT / "time.csv")
    require(
        [(r["trial"], r["views"]) for r in rows]
        == [
            (str(i), str(v))
            for i in range(3)
            for v in ((32, 36) if i % 2 == 0 else (36, 32))
        ],
        "schedule",
    )
    for n, prefix in (("32", "previous-"), ("36", "")):
        selected = [r for r in rows if r["views"] == n]
        file = CURRENT / (prefix + "allocations.csv")
        digest = sha256(file.read_bytes()).hexdigest()
        require(all(r["digest"] == digest for r in selected), "allocation digest")
        limits = (CURRENT / (prefix + "limits.txt")).read_text().splitlines()
        require(len(limits) == 2, "limits")
        for full, line in zip(("false", "true"), limits):
            settings = dict(k.split("=") for k in line.split())
            require(
                settings["full"] == full
                and int(settings["shared"]) + int(settings["largest"])
                == int(settings["exact"])
                and int(settings["prepared"])
                == sum(int(r["reserved"]) for r in read(file)),
                (n, full),
            )
        wall = [float(r["wall_s"]) for r in selected]
        cpu = [float(r["user_s"]) + float(r["sys_s"]) for r in selected]
        rss = [int(r["rss_kib"]) / 1024 for r in selected]
        require(min(wall) > 0 and min(cpu) > 0 and min(rss) > 0, "measurement")
        print(
            n,
            "views per market, wall min/median/max",
            *(round(x, 4) for x in (min(wall), median(wall), max(wall))),
            "median CPU",
            round(median(cpu), 4),
            "peak MiB",
            round(max(rss), 3),
        )


def mutants():
    first, *cases, last = read(CURRENT / "mutations.csv")
    require(
        first["status"] == last["status"] == "clean" and len(cases) == 10, "controls"
    )
    for r in cases:
        require(
            r["tests"] == first["tests"] == last["tests"] == "5"
            and r["status"] == "killed"
            and r["exit"] == "101"
            and r["failed"],
            r,
        )
        if r["case"] == "wrap_cache":
            require(
                "shared_resolution_preserves_late_wearer_counts_and_level_keys"
                in r["failed"],
                "level alias",
            )
            require(
                "single_raw_capture_serves_every_requested_profile_once" in r["failed"],
                "raw alias",
            )
    print(
        "10 compiled mutants detected, including modulo 16 on one level and one real market"
    )


if __name__ == "__main__":
    market()
    timing()
    mutants()
