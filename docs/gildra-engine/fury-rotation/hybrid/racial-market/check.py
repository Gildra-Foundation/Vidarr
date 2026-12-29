"""Reconcile old views, maximum-budget counts, reservations and mutation outcomes."""

import csv
from pathlib import Path

HERE = Path(__file__).resolve().parent


def read(name):
    with (HERE / name).open() as fp:
        return list(csv.DictReader(fp))


def require(ok, label):
    if not ok:
        raise ValueError(label)


def index(name):
    rows = read(name)
    result = {(r["snapshot"], r["realm"], r["wearer"]): r for r in rows}
    require(len(rows) == len(result), "duplicate identity")
    return result


old = index("../independent-bounds/views.csv")
views = index("views.csv")
require(
    len(old) == 224
    and len(views) == 392
    and all(views[k] == row for k, row in old.items()),
    "legacy views",
)
new = {
    "Draenei",
    "DracthyrHorde",
    "DracthyrAlliance",
    "PandarenAlliance",
    "PandarenHorde",
    "KulTiran",
}
markets = {(s, r): int(row["rows"]) for (s, r, w), row in old.items()}
require(len(markets) == 14 and sum(markets.values()) == 428022, "capture count")
new_keys = {
    (s, r, f"{name}{level}") for s, r in markets for name in new for level in (81, 90)
}
require(views.keys() - old.keys() == new_keys, "partial race matrix")
for key in new_keys:
    snap, realm, actor = key
    row = views[key]
    lots = int(row["head"]) + int(row["chest"])
    require(
        int(row["rows"]) == markets[snap, realm] and row["level"] == actor[-2:],
        "identity",
    )
    peers = [
        r
        for (s, m, w), r in views.items()
        if s == snap and m == realm and r["level"] == row["level"]
    ]
    offer_cap = max(int(r["head"]) + int(r["chest"]) for r in peers)
    require(
        0 < lots <= int(row["offers"]) == offer_cap
        and max(int(r["pairs"]) for r in peers) + offer_cap + 1 == int(row["limit"]),
        "reservation",
    )
print("428022 raw rows, 14 markets, 224 identical prior views, 168 additional views")
for level in ("81", "90"):
    rows = [views[k] for k in new_keys if k[-1].endswith(level)]
    print(
        level,
        "largest head+chest pool",
        max(int(r["head"]) + int(r["chest"]) for r in rows),
        "largest pair set",
        max(int(r["pairs"]) for r in rows),
    )
memory = read("allocations.csv")
require(
    len(memory) == 14
    and {(r["capture"], r["realm"]) for r in memory} == markets.keys(),
    "allocation scope",
)
for r in memory:
    require(
        int(r["prepare_peak"]) <= int(r["scratch"])
        and int(r["payload"]) <= int(r["prepare_live"]) <= int(r["reserved"]),
        "allocation limit",
    )
    require(
        int(r["catalog_live"]) <= 2 << 20 and int(r["catalog_peak"]) <= 32 << 20,
        "catalog limit",
    )
print(
    "maximum incremental peak MiB",
    round(max(int(r["prepare_peak"]) for r in memory) / 2**20, 2),
)
print(
    "retained views MiB", round(sum(int(r["prepare_live"]) for r in memory) / 2**20, 2)
)
print("view reservation MiB", round(sum(int(r["reserved"]) for r in memory) / 2**20, 2))
edits = read("mutations.csv")
require(
    [r["status"] for r in edits] == ["clean"] + 8 * ["killed"] + ["clean"], "mutations"
)
require(
    all(r["tests"] == "4" and r["exit"] == "101" and r["failed"] for r in edits[1:-1]),
    "mutation test inventory",
)
print("8 killed mutants")
