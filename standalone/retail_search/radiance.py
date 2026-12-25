"""M52 combat check for the exact US 3676 Radiance variant."""

import argparse
import csv
import json
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

from .legacy_effect import cases, simulate
from .market_effects import digest

ITEM = 219672
BUFF = 454785


def validate(actor, slot):
    buffs = [b for b in actor["buffs"] if b.get("spell") == BUFF]
    if not slot:
        if buffs or any(i.get("id") == ITEM for i in actor["gear"].values()):
            raise ValueError("Radiance already present")
        return 0
    item = actor["gear"][slot]
    if (
        item["id"] != ITEM
        or item["ilevel"] != 80
        or item["unknown_bonus_count"]
        or item["gildra_item_spells_v1"] != [463108, 1, 0, -1, -1]
        or item["gildra_item_handlers_v1"] != [454559, 0, 0, 0]
        or not item["unique_equipped"]
    ):
        raise ValueError("unexpected deck")
    if len(buffs) > 1:
        raise ValueError("ambiguous buff")
    return buffs[0]["uptime"] if buffs else 0


def run(binary, actors, cohort, output):
    build = digest(binary)
    with cohort.open() as f:
        rows = [r for r in map(json.loads, f) if r["itemId"] == ITEM]
    if (
        len({r["spec"] for r in rows}) != 40
        or len(rows) != 40
        or any(
            r["lots"] != [[3676, 2]]
            or r["snapshot"] != "us-20261225-0018"
            or r["key"] != "auction:e28bada5c76d9e11bb260df5d53aa0bf"
            for r in rows
        )
    ):
        raise ValueError("wrong market cohort")
    jobs = {}
    for c in cases(actors, rows):
        if c["change"] != f"{c['slot']}=,id=219672,source=local,bonus_id=13670":
            raise ValueError("wrong variant")
        jobs.setdefault(c["spec"], {})[c["slot"]] = c

    def compare(spec):
        changes = jobs[spec]
        if set(changes) != {"trinket1", "trinket2"}:
            raise ValueError("incomplete slot set")
        base = simulate(binary, actors, dict(changes["trinket1"], change=""))
        validate(base, None)
        dps = base["collected_data"]["dps"]["mean"]
        for slot, c in sorted(changes.items()):
            actor = simulate(binary, actors, c)
            uptime = validate(actor, slot)
            result = actor["collected_data"]["dps"]["mean"]
            yield [
                spec,
                slot,
                dps,
                result,
                100 * (result / dps - 1),
                uptime,
                build,
                c["player"],
            ]

    tmp = output.with_suffix(".tmp")
    with tmp.open("w") as f, ThreadPoolExecutor(max_workers=2) as pool:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(
            ["spec", "slot", "base", "deck", "gainPct", "uptimePct", "build", "player"]
        )
        for group in pool.map(lambda spec: list(compare(spec)), sorted(jobs)):
            out.writerows(group)
            f.flush()
    tmp.replace(output)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("binary", "actors", "cohort", "output"):
        p.add_argument(arg, type=lambda s: Path(s).resolve())
    run(**vars(p.parse_args()))
