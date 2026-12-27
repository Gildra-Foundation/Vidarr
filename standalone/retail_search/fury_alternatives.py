"""Requote M69 weapon enchants and simulate every legal replacement before ranking."""

from pathlib import Path
from .fury_build import Native
import argparse
import json
from collections import defaultdict
from .fury_combinations import attach, order
from .fury_confirm import run as confirm
from .fury_screen import run as screen, offers
from .fury_verify import results
from .market_effects import digest
from .fury_report import write


def inputs(root):
    hosts = {}
    for cmd, (realm, key, lot, slot, item, *_) in offers(
        root / "m49/catalog", root / "m62/staged/rust.jsonl"
    ):
        host = dict(
            realm=realm,
            commands=[cmd],
            parts=[[slot, key, lot[0], lot[1], item]],
            cost=lot[1],
        )
        hosts[realm, key, slot] = host
    path = root / "m69/alternatives.jsonl"
    if (
        digest(path)
        != "23af2adfd71966bfd4e48676b11629937bf32f77b63df601a8c13ca633f43635"
    ):
        raise ValueError("unverified purchases")
    with path.open() as f:
        rows = list(map(json.loads, f))
    for row in rows:
        q = row["consumable"]
        if q["restricted"] or row != attach(hosts[q["realm"], q["key"], q["slot"]], q):
            raise ValueError("unverified enchant receipt")
    if len(set(tuple(r["commands"]) for r in rows)) != len(rows) or len(rows) != 472:
        raise ValueError("missing or duplicate enchantments")
    return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=lambda s: Path(s).resolve())
    p.add_argument("--workers", type=int, default=6)
    p.add_argument(
        "--report",
        type=Path,
        default=Path("../docs/gildra-engine/fury-enchants-m70.csv"),
    )
    a = p.parse_args()
    root = a.root
    rows = inputs(root)
    out = root / "m70/enchants"
    screen(
        Native.ENCHANTS.executable(root),
        root / "m52/actors/fury-warrior",
        out,
        [r["commands"] for r in rows],
        20,
        207121,
        a.workers,
        version=Native.ENCHANTS,
    )
    data = results(out)
    groups = defaultdict(list)
    for r in rows:
        dps, base, _ = data[tuple(r["commands"])]
        groups[r["realm"]].append(dict(r, ratio=dps / base))
    finalists = [r for group in groups.values() for r in sorted(group, key=order)[:5]]
    (out / "top.json").write_text(json.dumps(finalists))
    # Include the two mana enchants on each hand in separate standalone fights.
    controls = [r for r in rows if r["consumable"]["simulationId"] in (2674, 6149)]
    if len(controls) != 8 or len(finalists) != 10 or len(data) != len(rows):
        raise ValueError("missing enchantment")
    confirm(
        root,
        out,
        750,
        a.workers,
        181003,
        commands=[r["commands"] for r in finalists + controls],
        version=Native.ENCHANTS,
    )
    with (out / "confirm.jsonl").open() as f:
        checked = {tuple(x["cmd"]): x for x in map(json.loads, f)}
    if set(checked) != {()} | {tuple(r["commands"]) for r in finalists + controls}:
        raise ValueError("missing confirmation")
    base = checked[()]["dps"]
    report = []
    for r in finalists + controls:
        key = tuple(r["commands"])
        actual = checked[key]
        slot, _, auction, _, item = r["parts"][0]
        report.append(
            dict(
                realm=r["realm"],
                auction=auction,
                slot=slot,
                item=item,
                effect=r["consumable"]["simulationId"],
                cost_copper=r["cost"],
                finalist=int(r in finalists),
                level=actual["levels"][0],
                dps=round(actual["dps"], 2),
                se=round(actual["se"], 2),
                base=round(base, 2),
                gain_pp=round(100 * (actual["dps"] / base - 1), 5),
            )
        )
    write(a.report, report)
