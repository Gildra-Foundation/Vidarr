"""Re-fight the five strongest level-81 receipts per snapshot and the owned set."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter
from .fury81_combat import run, SEED, SEED_SCREEN
from .fury81_probe import report_name
from .fury81_screen import commands, plans, N
from .fury_build import Native
from .fury_report import write


def finalists(markets, scores):
    jobs = {commands(r) for m in markets for r in m["rows"]}
    by_key = {tuple(r["commands"]): r["dps"] for r in scores}
    if (
        set(by_key) != jobs
        or len(by_key) != len(scores)
        or len({r["base"] for r in scores}) != 1
        or any(
            r["n"] != N or r["seed"] != SEED_SCREEN or not 0 < r["dps"] < float("inf")
            for r in scores
        )
    ):
        raise ValueError("incomplete or inconsistent screening")
    for market in markets:
        by_command = {}
        for row in sorted(market["rows"], key=lambda r: (r["cost"], commands(r))):
            by_command.setdefault(commands(row), row)
        ordered = sorted(by_command.values(), key=lambda r: -by_key[commands(r)])
        if len(ordered) < 5:
            raise ValueError("insufficient controls")
        yield market, ordered[:5]


def validate(row, actual, base, metadata):
    if actual["consumes"] != base["consumes"]:
        raise ValueError("changed consumables")
    selected = {report_name(x["slot"]): x for x in row["parts"]}
    if (
        len(selected) != len(row["parts"])
        or not selected.keys() <= actual["gear"].keys()
    ):
        raise ValueError("missing slot")
    for slot, v in actual["gear"].items():
        if slot not in selected:
            if v != base["gear"][slot]:
                raise ValueError(f"unintended change in {slot}")
            continue
        x = selected[slot]
        probe = metadata[json.dumps(x["change"], sort_keys=True)]
        if (
            v["id"] != x["change"]["itemId"]
            or v["ilevel"] != x["level"]
            or any(
                v[k] != probe[k]
                for k in (
                    "id",
                    "ilevel",
                    "required_level",
                    "encoded_item",
                    "gildra_applied_stats_v1",
                    "item_class",
                    "item_subclass",
                    "inventory_type",
                    "unique_equipped",
                    "set_id",
                )
            )
        ):
            raise ValueError(f"incorrect applied variant in {slot}")


def confirm(binary, folder):
    start = perf_counter()
    markets = plans(folder)
    with (folder / "screen.jsonl").open() as f:
        groups = list(finalists(markets, list(map(json.loads, f))))
    base = json.loads((folder / "owned.json").read_bytes())
    with (folder / "metadata.jsonl").open() as f:
        metadata = {
            json.dumps(r["change"], sort_keys=True): r["item"]
            for r in map(json.loads, f)
            if "item" in r
        }
    jobs = {(): dict(parts=[])}
    for _, rows in groups:
        for r in rows:
            jobs[commands(r)] = r

    def one(c):
        result = run(binary, c, 2000, SEED)
        validate(jobs[c], result, base, metadata)
        return dict(commands=c, **{k: result[k] for k in ("dps", "se", "seed", "n")})

    data = {}
    with ThreadPoolExecutor(max_workers=2) as pool, (folder / "confirm.jsonl").open(
        "w"
    ) as f:
        for i, r in enumerate(pool.map(one, jobs), 1):
            data[r["commands"]] = r
            print(json.dumps(r), file=f, flush=True)
            print(i, len(jobs), round(perf_counter() - start, 2), flush=True)
    ref = data[()]
    if ref["dps"] != base["dps"]:
        raise ValueError("baseline changed")
    rows = []
    for market, choices in groups:
        best = min(
            choices, key=lambda r: (-data[commands(r)]["dps"], r["cost"], commands(r))
        )
        w = data[commands(best)]
        parts = best["parts"]
        rows.append(
            dict(
                snapshot=market["snapshot"],
                realm=market["realm"],
                home=int(market["realm"] == 1925),
                raw=market["total"],
                resolved_slots=market["slots"],
                higher_lots=market["counts"]["potential"],
                purchase_controls=len(market["rows"]),
                first_rank=1 + choices.index(best),
                slots="+".join(p["slot"] for p in parts),
                item_ids="+".join(str(p["change"]["itemId"]) for p in parts),
                levels="+".join(str(p["level"]) for p in parts),
                copper=best["cost"],
                fights=w["n"],
                seed=w["seed"],
                owned=round(ref["dps"], 3),
                owned_se=round(ref["se"], 3),
                dps=round(w["dps"], 3),
                se=round(w["se"], 3),
                gain_pp=round(100 * (w["dps"] / ref["dps"] - 1), 5),
                receipt=sha256(json.dumps(best, sort_keys=True).encode()).hexdigest(),
            )
        )
    write(folder / "results.csv", rows)
    keys = sorted({key for m in markets for key in m["counts"]})
    write(
        folder / "coverage.csv",
        [
            dict(
                snapshot=m["snapshot"],
                realm=m["realm"],
                raw=m["total"],
                **{k: m["counts"].get(k, 0) for k in keys},
            )
            for m in markets
        ],
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=lambda s: Path(s).resolve())
    p.add_argument("folder", type=Path)
    a = p.parse_args()
    binary = Native.ENCHANTS.executable(a.root)
    Native.ENCHANTS.verify(binary)
    confirm(binary, a.folder)
