"""Paired native experiment for Prophecy Tarot, restricted to the replay builds."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re

from .simc_live import simulate_report, check_report

ITEM, SPELL = 128978, 226221
ROW = "31774, 226221, 128978,   0,   5,    0,      -1,      -1"
PATH = "engine/dbc/generated/item_effect.inc"


def verify_control(source, control):
    original = (source / PATH).read_text()
    rows = re.findall(r"\{\s*(\d+,\s*\d+,\s*128978,.*?)\s*\}", original)
    if rows != [ROW] or (control / PATH).read_text() != original.replace(
        ROW, ROW.replace("226221", "     0")
    ):
        raise ValueError("expected only the audited Tarot effect to be disabled")
    return control / "engine/simc"


def compare(binary, control_binary, profile, spec, slot, encoded):
    def measure(executable, disabled):
        report = simulate_report(executable, profile, {slot: encoded}, 100, 34001)
        score = check_report(report, spec, {}, 100, 34001, 120)
        actor = report["sim"]["players"][0]
        item = actor["gear"][slot]
        if (
            item["id"] != ITEM
            or item["inventory_type"] != 12
            or item["set_id"] != 0
            or item["unknown_bonus_count"]
            or item.pop("gildra_no_item_effects") is not disabled
            or any(
                a.get("id") == SPELL or a.get("item_id") == ITEM for a in actor["stats"]
            )
            or any(b.get("spell") == SPELL for b in actor["buffs"])
        ):
            raise ValueError("unexpected Tarot action or metadata")
        # Removing the effect also enables stat-only scaling diagnostics.
        item.pop("gildra_scaling_inputs_v1", None)
        return score, item, actor["stats"], actor["buffs"]

    live = measure(binary, False)
    if live != measure(control_binary, True):
        raise ValueError(f"Tarot changes combat in {slot}: {encoded}")
    return live[0]


def verify_variants(binary, source, control, profile, spec, variants, rows, encode):
    disabled = verify_control(source, Path(control))
    tests = []
    for v, row in zip(variants, rows, strict=True):
        if v["change"]["itemId"] != ITEM:
            continue
        if (
            row.get("expected") != [("other", SPELL)]
            or row["found"]
            or not row["baseDriversOnly"]
            or row["empty"]
        ):
            continue
        tests.append((row, encode(v["change"])))

    def check(test):
        row, encoded = test
        row["tarotControl"] = [
            compare(binary, disabled, profile, spec, slot, encoded)
            for slot in ("trinket1", "trinket2")
        ]

    with ThreadPoolExecutor(5) as pool:
        list(pool.map(check, tests))
