"""Reprobe M51 weapon omissions, retaining an unchanged control per actor and region."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from .market_effects import digest
from .market_metadata import page_status
from .market_weapons import load


def pages(path, build):
    data = path.read_bytes()
    plan = json.loads(data)
    name = path.name.removesuffix(".input.json")
    rows = plan["variants"]
    probe = "isolated-main-hand-v1" if plan["spec"] == "frost-death-knight" else ""
    results = {}

    def collect(req, row, status):
        if req["key"] in results:
            raise ValueError("duplicate key")
        results[req["key"]] = (row, status)

    for i in range(0, len(rows), 64):
        page_status(
            path.parent / (name + ".pages") / f"{i:05d}.json",
            rows[i : i + 64],
            sha256(data).hexdigest(),
            build,
            False,
            probe,
            collect,
            raw_version=2,
        )
    return plan, results


def main(source, old, target, verify):
    old_build = digest(old)
    if verify:
        build = digest(verify)
        templates, budgets = load(verify.parent / "dbc/generated")
        if old_build == build:
            raise ValueError("same binary")
    else:
        target.mkdir()
    gaps = controls = 0
    for path in sorted(source.glob("*.input.json")):
        plan, before = pages(path, old_build)
        selected = []
        for req in plan["variants"]:
            row, status = before[req["key"]]
            if (
                status == "native_resolved"
                and row["itemClassId"] == 2
                and not row.get("weapon")
            ):
                selected.append(req)
        gaps += len(selected)
        control = plan["variants"][0]
        if control in selected or before[control["key"]][1] != "native_resolved":
            raise ValueError("invalid control")
        controls += 1
        data = json.dumps(
            {**plan, "variants": [control, *selected]}, separators=(",", ":")
        ).encode()
        out = target / path.name
        if not verify:
            out.write_bytes(data)
            continue
        if out.read_bytes() != data:
            raise ValueError("plan drift")
        _, after = pages(out, build)
        if after[control["key"]] != before[control["key"]]:
            raise ValueError("control drift")
        for req in selected:
            key = req["key"]
            row, status = after[key]
            weapon = row.pop("weapon")
            if (
                (row, status) != before[key]
                or weapon["maxDamage"] != 0
                or weapon["combatDps"] <= 0
            ):
                raise ValueError("unexpected weapon change")
            ident = row["itemId"]
            template = templates[ident]
            if template[:2] != (row["inventoryType"], row["itemSubclassId"]):
                raise ValueError("template mismatch")
            bucket = [table[row["itemLevel"] - 1][row["quality"]] for table in budgets]
            print(
                path.name,
                key,
                ident,
                *template,
                *bucket,
                *(
                    weapon[k]
                    for k in (
                        "minDamage",
                        "maxDamage",
                        "speedSeconds",
                        "dps",
                        "combatDps",
                    )
                ),
            )
    if (controls, gaps) != (80, 396):
        raise ValueError((controls, gaps))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("source", "old", "target"):
        p.add_argument(arg, type=Path)
    p.add_argument("--verify", type=Path)
    main(**vars(p.parse_args()))
