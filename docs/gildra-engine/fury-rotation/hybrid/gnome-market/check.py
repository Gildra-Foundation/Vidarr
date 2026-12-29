"""Audit the new equipment masks, reservations and mutation evidence."""

import csv
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent


def read(name):
    with (HERE / name).open() as fp:
        return list(csv.DictReader(fp))


[gnome] = [r for r in read("../racial-gaps/races.csv") if r["race"] == "gnome"]
assert [gnome[k] for k in ("m70", "client", "faction", "base81", "base90")] == [
    "7",
    "7",
    "alliance",
    "189",
    "617",
]
assert set(gnome["reviewed_spells"].split()) == {"92680", "154746"}
effects = {
    r["spell"]: r for r in read("../racial-gaps/effects.csv") if r["number"] == "1"
}
assert (effects["92680"]["aura"], float(effects["92680"]["base"])) == ("193", 1)
assert (effects["154746"]["aura"], float(effects["154746"]["base"])) == ("132", 5)


def index(name, size):
    rows = read(name)
    result = {(r["snapshot"], r["realm"], r["wearer"]): r for r in rows}
    assert len(rows) == len(result) == size
    return result


old = index("../racial-market/views.csv", 392)
new = index("views.csv", 448)
assert all(new[key] == row for key, row in old.items())
markets = {(s, r): int(row["rows"]) for (s, r, _), row in old.items()}
assert len(markets) == 14 and sum(markets.values()) == 428022
fresh = {
    (s, r, f"{race}{level}")
    for s, r in markets
    for race in ("Gnome", "NightElf")
    for level in (81, 90)
}
assert new.keys() - old.keys() == fresh
for (s, r, w), row in new.items():
    assert int(row["rows"]) == markets[s, r] and w.endswith(row["level"])
    offers = int(row["head"]) + int(row["chest"])
    assert 0 < offers <= int(row["offers"])
    assert offers + int(row["pairs"]) + 1 <= int(row["limit"])
print("428022 raw rows, 14 markets, 392 previous views unchanged, 56 new views")
for level in ("81", "90"):
    rows = [new[k] for k in fresh if k[-1].endswith(level)]
    print(
        level,
        "max head+chest lots",
        max(int(r["head"]) + int(r["chest"]) for r in rows),
        "max unique pairs",
        max(int(r["pairs"]) for r in rows),
    )

memory = read("allocations.csv")
assert (
    len(memory) == 14 and {(r["capture"], r["realm"]) for r in memory} == markets.keys()
)
for row in memory:
    assert int(row["prepare_peak"]) <= int(row["scratch"])
    assert int(row["payload"]) <= int(row["prepare_live"]) <= int(row["reserved"])
    assert int(row["catalog_live"]) <= 2 << 20 and int(row["catalog_peak"]) <= 32 << 20
print(
    "max incremental peak MiB",
    round(max(int(r["prepare_peak"]) for r in memory) / 2**20, 2),
)
for key in ("prepare_live", "reserved"):
    print(key, "MiB", round(sum(int(r[key]) for r in memory) / 2**20, 2))

statuses = Counter()
for name, count in (("stats.csv", 4), ("mutations.csv", 6), ("boundary.csv", 2)):
    first, *mutants, last = read(name)
    assert first["status"] == last["status"] == "clean" and len(mutants) == count
    for row in mutants:
        assert row["tests"] == first["tests"] == last["tests"]
        statuses[row["status"]] += 1
        if row.get("case") == "wrap_cache":
            assert row["status"] == "survived" and row["exit"] == "0"
        else:
            assert row["status"] == "killed" and row["exit"] == "101" and row["failed"]
print("mutants", dict(statuses))
# Each level uses a separate Variants cache. The modulo-16 mutant is
# injective within both sets of wearer indices, unlike the boundary mutants.
for level, start in (("81", 0), ("90", 16)):
    count = len({w for _, _, w in new if w.endswith(level)})
    assert len({i % 16 for i in range(start, start + count)}) == count == 16
    assert len({i % 15 for i in range(start, start + count)}) < count
