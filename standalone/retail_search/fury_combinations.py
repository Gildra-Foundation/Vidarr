"""Expand slot leaders, keep exact receipts, and check them against the native APL."""

from collections import defaultdict
from itertools import combinations
from pathlib import Path
import argparse
import json
from .fury_screen import run

BUDGET = 12500000


def singletons(path):
    groups = defaultdict(dict)
    for line in path.open():
        cmd, row, dps, base = json.loads(line)
        realm, key, (auction, price, _), slot, item, *_ = row
        receipt = dict(
            realm=realm,
            commands=[cmd],
            ratio=dps / base,
            cost=price,
            parts=[[slot, key, auction, price, item]],
            kind="single",
        )
        old = groups[realm].get(cmd)
        if old is None or order(receipt) < order(old):
            groups[realm][cmd] = receipt
    return {realm: sorted(rows.values(), key=order) for realm, rows in groups.items()}


def order(r):
    return -r["ratio"], r["cost"], r["commands"], r["parts"]


def combine(a, b):
    # Test distinct hosts only. Each is already admitted against the owned loadout.
    parts = a["parts"] + b["parts"]
    if a["realm"] != b["realm"] or any(
        len({p[i] for p in parts}) != len(parts) for i in [0, 2, 4]
    ):
        return None
    cost = a["cost"] + b["cost"]
    if cost > BUDGET:
        return None
    return dict(
        realm=a["realm"],
        commands=a["commands"] + b["commands"],
        ratio=a["ratio"] * b["ratio"],
        cost=cost,
        parts=parts,
        kind="pair",
    )


def attach(host, q):
    slot, key, auction, price, _ = host["parts"][0]
    if (q["realm"], q["key"], q["slot"], q["auctionId"], q["hostPrice"]) != (
        host["realm"],
        key,
        slot,
        auction,
        price,
    ):
        raise ValueError("quote no longer matches the auction")
    if (
        q["socket"] != {"enchant": -1, "gem": 0}[q["kind"]]
        or not 0 < q["price"] <= BUDGET - price
    ):
        raise ValueError("unsupported socket or price")
    field = {"enchant": "enchant_id", "gem": "gem_id"}[q["kind"]]
    cmd = host["commands"][0] + f',{field}={int(q["simulationId"])}'
    return dict(
        host, commands=[cmd], kind=q["kind"], cost=price + q["price"], consumable=q
    )


def expand(groups, path):
    hosts = {}
    for realm, rows in groups.items():
        leaders = {}
        for row in rows:
            leaders.setdefault(row["parts"][0][0], row)
            slot, key, *_ = row["parts"][0]
            hosts[realm, key, slot] = row
        for a, b in combinations(leaders.values(), 2):
            pair = combine(a, b)
            if pair:
                yield pair
    # A single quoted consumable on the highest ranked eligible host per slot.
    # Limit the diagnostic to known MID2 enchants and ordinary gems, socket 0.
    options = {}
    with path.open() as f:
        for line in f:
            q = json.loads(line)
            if (
                q["restricted"]
                or q["socket"] > 0
                or q["simulationId"]
                not in (
                    7961,
                    8001,
                    7987,
                    8163,
                    7963,
                    7967,
                    8689,
                    240918,
                    240892,
                    240908,
                    240900,
                )
            ):
                continue
            host = hosts.get((q["realm"], q["key"], q["slot"]))
            if not host or host["parts"][0][2] != q["auctionId"]:
                continue
            if (
                host["cost"] != q["hostPrice"]
                or not 0 < q["price"] <= BUDGET - host["cost"]
            ):
                raise ValueError("quote changed")
            k = q["realm"], q["slot"], q["simulationId"]
            if k not in options or order(host) < order(options[k][0]):
                options[k] = (host, q)
    for host, q in options.values():
        yield attach(host, q)


def main(root, out):
    groups = singletons(out / "rank/rank.jsonl")
    extra = list(expand(groups, out / "enhancements.jsonl"))
    (out / "extra.json").write_text(json.dumps(extra))
    run(
        root / "m51/simc/engine/simc",
        root / "m52/actors/fury-warrior",
        out / "extra",
        [r["commands"] for r in extra],
        20,
        171001,
        4,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("root", "out"):
        p.add_argument(arg, type=lambda s: Path(s).resolve())
    main(**vars(p.parse_args()))
