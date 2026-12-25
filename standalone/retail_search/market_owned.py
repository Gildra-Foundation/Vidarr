"""Resolve M40 armory gear without combat and compare to isolated actor imports."""

import argparse
import csv
import gzip
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from .legacy_effect import simulate
from .market_effects import digest
from .market_equipment import FIXTURES
from .market_thresholds import BUILD


def actors():
    with gzip.open(FIXTURES / "role-market-m41.json.gz") as f:
        return json.load(f)["controls"]


def requests(output):
    with output.open("w") as f:
        for actor in actors():
            for item in actor["equipment"]:
                if item.keys() - {"slot", "item", "bonus_list"}:
                    raise ValueError("unexpected enhancement")
                bonuses = item.get("bonus_list", [])
                print(
                    actor["id"],
                    actor["spec"],
                    item["slot"]["type"],
                    item["item"]["id"],
                    0,
                    0,
                    0,
                    0,
                    0,
                    len(bonuses),
                    *bonuses,
                    file=f,
                )


def profile(a):
    return f"profile {a['id']} {a['race']} {a['talents']}"


def prepare(answers, output):
    with answers.open() as f, output.open("w") as out:
        for actor in actors():
            print(profile(actor), file=out)
            for item in actor["equipment"]:
                line = next(f)
                if line.split()[:4] != [
                    str(actor["id"]),
                    actor["spec"],
                    item["slot"]["type"],
                    "stats",
                ]:
                    raise ValueError("unverified actor gear")
                out.write(line)
        if next(f, None):
            raise ValueError("extra answers")


def audit(binary, root, answers, output):
    if digest(binary) != BUILD:
        raise ValueError("expected M51")

    def check(actor):
        name = actor["spec"]
        folder = root / name
        if (
            json.loads((folder / "equipment.json").read_bytes())["equipped_items"]
            != actor["equipment"]
        ):
            raise ValueError("actor drift")
        args = json.loads((folder / "plans.json").read_bytes())["args"]
        args = [
            {
                "report_details=0": "report_details=1",
                "deterministic=1": "deterministic=0",
            }.get(a, a)
            for a in args
        ]
        data = simulate(binary, root, dict(spec=name, args=args, changes=[]))
        return data["gear"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        native = dict(
            zip((a["spec"] for a in actors()), pool.map(check, actors()), strict=True)
        )
    with answers.open() as f, output.open("w") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["spec", "slot", "id", "level", "deltas"])
        for actor in actors():
            name = actor["spec"]
            for item in actor["equipment"]:
                slot = item["slot"]["type"]
                row = next(f).split()
                if row[:3] != [str(actor["id"]), name, slot]:
                    raise ValueError("row drift")
                field = (
                    slot.lower()
                    .replace("finger_", "finger")
                    .replace("trinket_", "trinket")
                )
                actual = native[name][
                    {"wrist": "wrists", "shoulder": "shoulders"}.get(field, field)
                ]
                if actual["id"] != item["item"]["id"]:
                    raise ValueError("item drift")
                if row[3] != "stats":
                    writer.writerow(
                        [name, slot, actual["id"], actual["ilevel"], row[4]]
                    )
                    continue
                delta = [
                    (i, int(a), v)
                    for i, (a, v) in enumerate(
                        zip(row[11:57], actual["gildra_applied_stats_v1"], strict=True)
                    )
                    if int(a) != v
                ]
                if int(row[4]) != actual["ilevel"]:
                    delta.append(("level", int(row[4]), actual["ilevel"]))
                writer.writerow(
                    [name, slot, actual["id"], actual["ilevel"], delta or ""]
                )
        if next(f, None):
            raise ValueError("extra answers")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    commands = p.add_subparsers(required=True)
    for fn, fields in (
        (requests, ["output"]),
        (prepare, ["answers", "output"]),
        (audit, ["binary", "root", "answers", "output"]),
    ):
        cmd = commands.add_parser(fn.__name__)
        for key in fields:
            cmd.add_argument(key, type=lambda s: Path(s).resolve())
        cmd.set_defaults(fn=fn)
    opts = vars(p.parse_args())
    opts.pop("fn")(**opts)
