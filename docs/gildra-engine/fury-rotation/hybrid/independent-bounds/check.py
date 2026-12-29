"""Audit the measured 224 views, recompute reservations and reject partial runs."""

import csv
from collections import defaultdict
from math import isfinite
from pathlib import Path
import re
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
MIB = 1 << 20
RACES = "BloodElf Pandaren Dwarf Human Tauren Goblin Worgen HighmountainTauren".split()
PINNED = {"BloodElf81", "Pandaren90", "Dwarf90"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def table(name):
    with (HERE / name).open() as stream:
        return list(csv.DictReader(stream))


def extract(log):
    text = log.read_text()
    require("test result: ok. 14 passed; 0 failed; 0 ignored" in text, "test count")
    rows = re.findall(r"support,(.*)", text)
    require(len(rows) == 224, "supported views")
    print("snapshot,realm,wearer,level,rows,head,chest,pairs,offers,limit")
    print(*rows, sep="\n")


def key(row):
    return row["snapshot"], row["realm"]


def check():
    markets = {key(t): t for t in table("../party-memory/bounds.csv")}
    require(
        len(markets) == 14 and sum(int(t["rows"]) for t in markets.values()) == 428022,
        "captures",
    )
    older = {(key(t), t["wearer"]): t for t in table("../equipped-budget/bounds.csv")}
    rows = table("views.csv")
    require(len(rows) == 224, "coverage")
    maxima = defaultdict(lambda: [0, 0])
    fixed = {}
    view_bytes = defaultdict(int)
    controls = defaultdict(int)
    for t in rows:
        id = key(t)
        level = int(t["level"])
        actor = t["wearer"]
        require(t["rows"] == markets[id]["rows"], id)
        require(actor in {f"{r}{level}" for r in RACES} and level in (81, 90), actor)
        require((id, actor) not in fixed, "duplicate")
        head, chest, pairs, offers, limit = map(
            int, (t[c] for c in ("head", "chest", "pairs", "offers", "limit"))
        )
        require(
            0 < head + chest <= offers
            and 0 <= pairs <= head * chest
            and pairs + offers + 1 <= limit,
            actor,
        )
        if actor in PINNED:
            old = older[id, actor]
            require(
                (head + chest, pairs, offers, limit)
                == tuple(int(old[c]) for c in ("offers", "pairs", "offers", "limit")),
                actor,
            )
        maximum = maxima[id, level]
        maximum[0] = max(maximum[0], head + chest)
        maximum[1] = max(maximum[1], pairs)
        fixed[id, actor] = (offers, limit)
        view_bytes[id] += 8192 + 40 * offers
        controls[id] = max(controls[id], limit * 4096)
    for (id, level), (offers, pairs) in maxima.items():
        for race in RACES:
            actor = race + str(level)
            if actor not in PINNED:
                require(fixed[id, actor] == (offers, offers + pairs + 1), (id, actor))
    require(len(maxima) == 28, "levels")
    sizes = table("allocations.csv")
    require(len(sizes) == len(markets), "allocations")
    catalog = 0
    retained = 0
    scratch = {}
    for t in sizes:
        id = t["capture"], t["realm"]
        m = markets[id]
        bucket = lambda s: 1 << (int(s) - 1).bit_length()
        demand = max(
            32 * MIB, 2 * MIB + bucket(m["decoded"]) + 2 * 384 * bucket(m["rows"])
        )
        require(int(t["scratch"]) == demand and id not in scratch, id)
        scratch[id] = demand
        require(int(t["reserved"]) == view_bytes[id], id)
        require(0 < int(t["prepare_live"]) == int(t["payload"]) <= view_bytes[id], id)
        require(int(t["prepare_live"]) <= int(t["prepare_peak"]) <= demand, id)
        require(0 < int(t["tables_live"]) <= int(t["tables_peak"]) <= 48 * MIB, id)
        require(
            0 <= int(t["catalog_live"]) <= min(2 * MIB, int(t["catalog_peak"]))
            and int(t["catalog_peak"]) <= 32 * MIB,
            id,
        )
        catalog += int(t["catalog_live"]) > 0
        retained += int(t["prepare_live"])
    require(catalog == 5, "catalogs")
    prepared = sum(view_bytes.values())
    shared = (48 + 8 * 2 + 2 * 5) * MIB + 16 * 262144 + 224 * 16384 + prepared
    limits = []
    for full in [False, True]:
        largest = max(demand + full * controls[id] for id, demand in scratch.items())
        limits.append(
            f"full={str(full).lower()} shared={shared} prepared={prepared} largest={largest} exact={shared+largest}"
        )
    require(limits == (HERE / "bounds.txt").read_text().splitlines(), "admission")
    print(
        "cover",
        len(rows),
        "views",
        len(maxima),
        "level maxima",
        len(older),
        "unchanged controls",
    )
    print(
        "retained",
        retained,
        "reserved",
        prepared,
        "peak_prepare",
        max(int(t["prepare_peak"]) for t in sizes),
    )
    for name in ("timing.csv", "timing-replay.csv"):
        print(name)
        times = table(name)
        require([int(t["run"]) for t in times] == [0, 1, 2], "schedule")
        for label, fn in [
            ("wall_s", lambda t: float(t["wall_s"])),
            ("cpu_s", lambda t: float(t["user_s"]) + float(t["sys_s"])),
            ("rss_MiB", lambda t: int(t["rss_kib"]) / 1024),
            ("preflight_us", lambda t: int(t["ns_per_plan"]) / 1000),
        ]:
            samples = [fn(t) for t in times]
            require(all(isfinite(s) and s > 0 for s in samples), label)
            print(
                label, f"{median(samples):.3f} [{min(samples):.3f},{max(samples):.3f}]"
            )
    mutants = table("mutations.csv")
    require(len(mutants) == len({t["case"] for t in mutants}) == 18, "mutations")
    require(
        mutants[0]["case"] == "baseline" and mutants[-1]["case"] == "restored",
        "controls",
    )
    for t in mutants:
        edited = t["case"] not in ("baseline", "restored")
        require(int(t["tests"]) == 11 and bool(t["failed"]) == edited, "tests")
        require(
            int(t["exit"]) == (101 if edited else 0)
            and t["status"] == ("killed" if edited else "clean"),
            t["case"],
        )
    print("mutations", len(mutants) - 2, "caught")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        extract(Path(sys.argv[1]))
    else:
        check()
