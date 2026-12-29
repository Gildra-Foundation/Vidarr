"""Summarize every Mag'har market, including rejected requests."""

from pathlib import Path
import csv

HERE = Path(__file__).resolve().parent


def read(path):
    with path.open() as stream:
        return list(csv.DictReader(stream))


def require(ok, label):
    if not ok:
        raise ValueError(label)


def check():
    rows = read(HERE / "cutoffs.csv")
    kits = ["eu81", "eu81b", "us81", "eu90", "eu90b", "us90"]
    limits = {
        (r["snapshot"], r["realm"], r["level"]): int(r["limit"])
        for r in read(HERE.parent / "ancestral-market/views.csv")
        if r["wearer"].startswith("MagharOrc")
    }
    observed = {(r["snapshot"], r["realm"], r["kit"]): r for r in rows}
    expected = {
        (snap, realm, kit)
        for snap, realm, level in limits
        for kit in kits
        if level in kit
    }
    require(expected == observed.keys() and len(rows) == 84, "coverage")
    for key, row in observed.items():
        snap, realm, kit = key
        level = row["level"]
        require(level in kit, key)
        ties, unique, feasible = (int(row[k]) for k in ("ties", "unique", "feasible"))
        require(
            0 <= ties < unique <= feasible and unique <= limits[snap, realm, level], key
        )
        lots = [int(row[k]) for k in ("head", "chest")]
        ratings = sorted(int(row[k]) for k in ("crit", "haste", "mastery", "vers"))
        if ties:
            require(any(lots) and ratings[1] == ratings[2] and max(ratings) > 0, key)
        else:
            require(not any(lots + ratings), key)
    pinned = observed["us-20261225-0018", "1151", "eu90"]
    require(
        [int(pinned[k]) for k in ("head", "chest", "crit", "haste", "mastery", "vers")]
        == [1860761620, 0, 445, 226, 275, 275],
        "EU head cutoff",
    )
    for kit in ("us90", "eu81"):
        require(observed["us-20261225-0018", "1151", kit]["ties"] == "0", kit)
    print("kit markets rejected feasible unique tied")
    for name in [*kits, "all"]:
        subset = [r for r in rows if name == "all" or name == r["kit"]]
        print(
            name,
            len(subset),
            sum(int(r["ties"]) > 0 for r in subset),
            *(sum(int(r[k]) for r in subset) for k in ("feasible", "unique", "ties"))
        )


if __name__ == "__main__":
    check()
