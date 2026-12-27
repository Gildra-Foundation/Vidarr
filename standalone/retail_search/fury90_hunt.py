"""M104. Optional level-220 Hunt rows plus matched and market controls."""

import argparse
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
import json
from math import isfinite
import subprocess

from .fury90_combat import control, line
from .fury90_hunt_native import cases, DECK, validate, SEED
from .fury90_inputs import FAST_METADATA, METADATA, inventory, static, verified
from .fury_report import write

HANDS = {"OFF_HAND", "MAIN_HAND"}
SLOTS = {"TRINKET_1": "trinket1", "TRINKET_2": "trinket2"}


def source(root):
    records = verified(root / "m82/market/metadata.jsonl", METADATA, FAST_METADATA)
    (raw,) = [
        r["item"]
        for r in records
        if r["change"]
        == dict(
            slot="trinket1", itemId=245829, bonusIds=[13669], contextId=0, modifiers=[]
        )
    ]
    validate(raw)
    item = static(
        dict(
            raw,
            gildra_no_item_effects=True,
            gildra_item_handlers_v1=[],
            gildra_item_spells_v1=[],
        ),
        "TRINKET_1",
    )
    if item is None:
        raise ValueError("incomplete deck")
    return item


def supported(plan, item):
    indices = [i for i, p in enumerate(plan.picks) if p.slot in SLOTS]
    if (
        len(indices) != 1
        or any(p.slot in HANDS for p in plan.picks)
        or len({p.slot for p in plan.picks}) != len(plan.picks)
    ):
        return None
    i = indices[0]
    deck = plan.picks[i]
    if (
        deck.command != SLOTS[deck.slot] + DECK
        or deck.level != 220
        or deck.equip.get("itemId") != item.ident
        or deck.equip.get("setId", 0) != 0
        or deck.item is not None
        or any(p.item is None for j, p in enumerate(plan.picks) if j != i)
    ):
        return None
    return replace(
        plan,
        picks=tuple(
            replace(p, item=item) if j == i else p for j, p in enumerate(plan.picks)
        ),
    )


class Hunt:
    """Optional final-outfit extension after Passive declines an M82 purchase."""

    def __init__(self, root):
        self._item = source(root)
        self._owned = control()[1]

    def inputs(self, plan, owned):
        if owned != self._owned:
            return None
        resolved = supported(plan, self._item)
        if resolved is None:
            return None
        (slot,) = [p.slot for p in plan.picks if p.slot in SLOTS]
        return resolved.inputs(owned).rstrip() + f" 245829 220 13669 {slot[-1]}\n"


def receipts(root):
    from .fury90_passive_report import restore, STAGES

    item = source(root)
    scopes = {
        scope: (base, {(p.slot, p.key): p for p in offers})
        for scope, base, offers in inventory(root)
    }
    choices = {}
    for stage, name, proposals, _ in STAGES:
        for row in verified(root / "picker" / f"{name}.jsonl", proposals):
            key = tuple(row["commands"])
            if key in choices or not any(c.endswith(DECK) for c in key):
                continue
            plan = restore(root, scopes, row)
            if supported(plan, item):
                choices[key] = (stage, plan, item)
    return choices


def command(exe, actor, n, mode):
    return [
        exe,
        "1",
        str(n),
        str(SEED),
        "--native",
        "120",
        "--hunt-counts",
        "--bloodlust-ms",
        "0",
        "--raid",
        "combined,skyfury",
        "--provisions",
        "--market-effects",
        *(["--hunt-220", mode] if mode else []),
        actor,
    ]


def scores(exe, actor, lines, n, mode):
    proc = subprocess.run(
        command(exe, actor, n, mode),
        input="".join(lines),
        text=True,
        check=True,
        stdout=subprocess.PIPE,
    )
    results = proc.stdout.splitlines()
    if len(results) != len(lines):
        raise ValueError("lost rank rows")
    for row in results:
        dps, se, count, starts, refresh, uptime, crit, mastery, rampage, mh = map(
            float, row.split()
        )
        if (
            count != n
            or not 0 < dps < float("inf")
            or not isfinite(se)
            or bool(mode) != bool(starts)
            or crit + mastery != int(bool(mode))
        ):
            raise ValueError("invalid trial")
        yield dict(
            dps=dps,
            se=se,
            starts=starts,
            refresh=refresh,
            uptime=uptime,
            ram=rampage,
            mh=mh,
        )


def native(folder, name, n, mode):
    report = json.loads((folder / f"{name}.json").read_bytes())
    (actor,) = report["sim"]["players"]
    buffs = {
        b["spell"]: b
        for b in actor["buffs"]
        if b.get("spell") in (1252487, 1252488, 1252486, 1252489)
    }
    expected = {
        "beast": {1252487},
        "humanoid": {1252488},
        "raid": {1252487, 1252488},
        "off": set(),
    }
    if mode == "off":
        reference = json.loads(
            (folder / f"{name.removesuffix('_off')}.json").read_bytes()
        )["sim"]["players"][0]
        if (
            actor["gear"] != reference["gear"]
            or actor["collected_data"]["buffed_stats"]
            != reference["collected_data"]["buffed_stats"]
        ):
            raise ValueError("unmatched off control")
    if buffs.keys() != (expected[mode] if name != "equipped" else set()):
        raise ValueError("unexpected native creature mode")
    dps = actor["collected_data"]["dps"]
    counts = {
        s["name"]: s["num_executes"]["mean"]
        for s in actor["stats"]
        if s["name"] in ("rampage", "auto_attack_mh")
    }
    if dps["count"] != n or report["sim"]["options"]["seed"] != SEED:
        raise ValueError("different sample")

    def total(field):
        return sum(b[field] for b in buffs.values())

    return dict(
        dps=dps["mean"],
        se=dps["mean_std_dev"],
        starts=total("start_count"),
        refresh=total("refresh_count"),
        uptime=total("uptime"),
        ram=counts["rampage"],
        mh=counts["auto_attack_mh"],
    )


def validate_extension(root, exe, actor, plans, owned):
    """Check mixed legacy and M104 rows against isolated controls."""
    policy = Hunt(root)
    base = line(owned, {})
    old = [supported(plan, item).inputs(owned) for _, plan, item in plans.values()]
    new = [policy.inputs(plan, owned) for _, plan, _ in plans.values()]

    def run(data, mode=None):
        cmd = command(exe, actor, 10, mode)
        cmd.remove("--hunt-counts")
        return subprocess.check_output(cmd, input="".join(data), text=True)

    reference = run([base]) + run(old, "raid")
    if run([base, *new]) != reference:
        raise ValueError("inconsistent mixed Hunt commands")


def compare_screen(root, folder, exe, actor, plans, owned):
    from .fury90_passive_report import STAGES

    n = 200
    (base,) = scores(exe, actor, [line(owned, {})], n, None)
    refs = {}
    for stage, _, _, fingerprint in STAGES:
        for r in verified(
            root / "picker" / stage / "fallback/scores.jsonl", fingerprint
        ):
            key = tuple(r["commands"])
            if key and key in plans:
                if (
                    plans[key][0] != stage
                    or r["n"] != 20
                    or r["seed"] != 207121
                    or key in refs
                ):
                    raise ValueError("unexpected short control")
                refs[key] = r
    if refs.keys() != plans.keys():
        raise ValueError("missing short control")
    lines = [supported(plan, item).inputs(owned) for _, plan, item in plans.values()]
    rows = []
    for key, rust in zip(plans, scores(exe, actor, lines, n, "raid"), strict=True):
        stage, plan, _ = plans[key]
        ref = refs[key]
        rows.append(
            dict(
                command_sha256=sha256(json.dumps(key).encode()).hexdigest(),
                stage=stage,
                slot=next(p.slot for p in plan.picks if p.slot in SLOTS),
                changes=len(plan.picks),
                enhanced=int(bool(plan.enhancements)),
                simc20=round(ref["dps"], 4),
                rust200=round(rust["dps"], 4),
                simc_se=round(ref["se"], 4),
                rust_se=round(rust["se"], 4),
                error_pct=round(100 * (rust["dps"] / ref["dps"] - 1), 5),
                gain_error_pp=round(
                    100 * (rust["dps"] / base["dps"] - ref["dps"] / ref["base"]), 5
                ),
            )
        )
    write(folder / "screen.csv", rows)


def report(root, folder, exe):
    raw, owned = control()
    actor = folder / "slayer.simc"
    actor.write_text(raw)
    verified_plans = receipts(root)
    print("available", len(verified_plans), flush=True)
    validate_extension(root, exe, actor, verified_plans, owned)
    records = []
    for name, key, mode, n in cases():
        active = bool(key) and mode != "off"
        if key:
            _, plan, item = verified_plans[key]
            row = supported(plan, item).inputs(owned)
        else:
            row = line(owned, {})
        sim = native(folder, name, n, mode)
        (rust,) = scores(exe, actor, [row], n, mode if active else None)
        if name == "equipped":
            native_base, rust_base = sim["dps"], rust["dps"]
        record = dict(
            name=name,
            n=n,
            seed=SEED,
            simc=sim["dps"],
            rust=rust["dps"],
            error_pct=100 * (rust["dps"] / sim["dps"] - 1),
            gain_error_pp=100 * (rust["dps"] / rust_base - sim["dps"] / native_base),
        )
        for field in ("se", "starts", "refresh", "uptime", "ram", "mh"):
            record["simc_" + field] = sim[field]
            record["rust_" + field] = rust[field]
        records.append(
            {k: round(v, 5) if isinstance(v, float) else v for k, v in record.items()}
        )
        print(name, records[-1]["error_pct"], records[-1]["gain_error_pp"], flush=True)
    write(folder / "controls.csv", records)
    compare_screen(root, folder, exe, actor, verified_plans, owned)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("exe", type=Path)
    options = parser.parse_args()
    report(options.root, options.folder, options.exe)
