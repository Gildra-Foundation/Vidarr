"""Audit selected physical copies against both catalog rows and raw auction lots."""

import csv
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
BASE = Path("../../apps/web/tests/auction/completion/fixtures")
SLOTS = "head neck shoulders chest waist legs feet wrists hands finger1 finger2 trinket1 trinket2 back main_hand off_hand".split()
INV = [
    (1,),
    (2,),
    (3,),
    (5, 20),
    (6,),
    (7,),
    (8,),
    (9,),
    (10,),
    (11,),
    (11,),
    (12,),
    (12,),
    (16,),
    (17,),
    (17,),
]


def require(ok, label):
    if not ok:
        raise ValueError(label)


def blob(path, digest, compressed=False):
    data = path.read_bytes()
    require(sha256(data).hexdigest() == digest, path)
    return json.loads(gzip.decompress(data) if compressed else data)


def unpack(name, realm):
    manifest, classes, req = json.loads(Path("captures.json").read_text())[name]
    root = BASE / name
    files = blob(root / "manifest.json", manifest)
    (record,) = [f for f in files["files"] if f["id"] == realm]
    raw = gzip.decompress((root / f"{realm}.json.gz").read_bytes())
    require(sha256(raw).hexdigest() == record["sha256"], "payload digest")
    auctions = {a["id"]: a for a in json.loads(raw)["auctions"]}
    require(len(auctions) == record["rows"], "row count")
    return (
        auctions,
        blob(root / "classes.json.gz", classes, True)["items"],
        blob(root / "requirements.json.gz", req, True)["items"],
        record["sha256"],
    )


def validate(row, kit, data):
    lots, kinds, req, digest = data
    require(row["digest"] == digest and row["kit"] == kit, "proof")
    require(set(row["proof"]) == set(SLOTS) == set(kit["slots"]), "16 slots")
    seen = set()
    ids = set()
    total = [0] * 6
    above = 0
    for i, slot in enumerate(SLOTS):
        p = row["proof"][slot]
        s = p["source"]
        require(
            s["digest"] == digest
            and s["slot"] == slot
            and s["region"] == row["region"],
            slot,
        )
        master = s["key"]
        lot = master["lot"]
        require(
            master["realm"] == row["realm"] and master["snapshot"] == row["snapshot"],
            slot,
        )
        require(
            kit["slots"][slot] == f"variant/{row['snapshot']}/{row['realm']}/{lot}",
            slot,
        )
        a = lots[lot]
        require(a["quantity"] == 1 and p["price"] == a["buyout"] > 0, "physical stock")
        if p["price"] > 12500000:
            above += 1
            require(row["region"] == "us" and i in (11, 12), "unaffordable purchase")
        item = a["item"]
        require(not item.get("pet_species_id"), slot)
        for key, default in [
            ("id", None),
            ("context", 0),
            ("bonus_lists", []),
            ("modifiers", []),
        ]:
            require(item.get(key, default) == s["item"][key], (slot, key))
        id = str(item["id"])
        require(id not in ids and lot not in seen, slot)
        seen.add(lot)
        ids.add(id)
        left, right = req[id]
        require(left == right, "catalog agreement")
        f = list(map(int, left))
        require(
            f[:8] == [-1] * 3 + [0] * 5
            and f[8] in (0, 65536)
            and f[9] & 3 == 0
            and f[10:12] == [0, 0],
            "unrestricted",
        )
        left, right = kinds[id]
        require(left == right and left[2] in INV[i] and f[13] == left[2], slot)
        if i in (0, 2, 3, 4, 5, 6, 7, 8):
            require(left[:2] == [4, 4], "plate")
        v = s["plain"]
        if i >= 14:
            w = v["weapon"]
            require(
                left[0] == 2
                and left[1] in (1, 5, 6, 8)
                and w == kit["weapons"][i - 14],
                slot,
            )
            require(
                0 < w[0] <= w[1] and w[2] > 0 and w[3] > 0 and v["stats"][0] > 0, slot
            )
        else:
            require(v["weapon"] is None and left[0] == 4, slot)
        require(v["level"] > 0 and all(x >= 0 for x in v["stats"]), slot)
        total = [a + b for a, b in zip(total, v["stats"], strict=True)]
    require(
        total == kit["stats"] and above == (2 if row["region"] == "us" else 0),
        "gear stats",
    )
    return sum(x["price"] for x in row["proof"].values()), above


def main(folder):
    source = (folder / "scan.json").read_bytes()
    kits = json.loads((folder / "kits.json").read_bytes())
    require(set(kits) == set("eu81 eu90 eu81b eu90b us81 us90".split()), "kits")
    visits = []
    for level, rows in zip((81, 90), json.loads(source), strict=True):
        require(
            len(rows) == len({(r["snapshot"], r["realm"]) for r in rows}) == 14,
            "all captures",
        )
        require(sum(x["rows"] for x in rows) == 428022, "all auctions")
        complete = Counter()
        for row in rows:
            require(row["level"] == level, level)
            require(
                all(
                    0 <= a <= b <= c
                    for a, b, c in zip(
                        row["item_ids"], row["lots"], row["ordinary"], strict=True
                    )
                ),
                "counts",
            )
            if row["all_slots_with_distinct_ids"]:
                complete[row["realm"]] += 1
            if "key" not in row:
                continue
            key = row["key"]
            visits.append(key)
            total, above = validate(
                row, kits[key], unpack(row["snapshot"], row["realm"])
            )
            print(key, "16 lots 16 distinct IDs", total, "copper", above, "above cap")
        require(complete == {1403: 3}, "complete sets in discovery sample")
    require(sorted(visits) == sorted(kits), "coverage")
    with (folder / "times.csv").open() as stream:
        times = list(csv.DictReader(stream))
    require([int(r["workers"]) for r in times] == [1, 2, 2, 1, 1, 2], "schedule")
    require(
        all(r["digest"] == sha256(source).hexdigest() for r in times), "determinism"
    )
    for n in (1, 2):
        group = [r for r in times if int(r["workers"]) == n]
        wall = [float(t["wall_ns"]) / 1e9 for t in group]
        cpu = [float(t["user_s"]) + float(t["system_s"]) for t in group]
        rss = max(int(t["rss_kib"]) for t in group) / 1024
        require(min(wall + cpu) > 0 and rss > 0, "measurements")
        print(
            n,
            "workers wall median [min,max] CPU median RSS peak MiB",
            f"{median(wall):.3f} [{min(wall):.3f},{max(wall):.3f}] {median(cpu):.3f} {rss:.3f}",
        )
    with (folder / "mutations.csv").open() as stream:
        edits = list(csv.DictReader(stream))
    require(
        len(edits) == len(set(x["mutation"] for x in edits)) == 16, "mutation count"
    )
    require(
        edits[0]["mutation"] == "baseline" and edits[-1]["mutation"] == "restored",
        "controls",
    )
    for i, edit in enumerate(edits):
        changed = 0 < i < len(edits) - 1
        require(
            edit["tests"] == "3"
            and bool(edit["failed"]) == changed
            and int(edit["exit"]) == (101 if changed else 0),
            "mutation outcome",
        )
    print("Rust audit driver mutations caught", len(edits) - 2)


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE)
