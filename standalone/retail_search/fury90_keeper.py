"""M81. Isolate Focus of Ulatek without removing the trinket or its strength.

Run python3 -m retail_search.fury90_keeper ROOT CSV from standalone. The
three controls use the same Slayer, options and seed in each rating cohort.
"""

import argparse
from collections import deque
import json
from math import isclose, trunc
from pathlib import Path
import re
from struct import pack, unpack
import subprocess

from .fury81_combat import args, SEED
from .fury90_import import archive
from .fury90_jade_native import armory_commands, verify_changes
from .fury90_native import FIGHTS, validate
from .fury_build import Native
from .fury_provisions import one, query
from .fury_report import write

MODES = {
    "off": [
        "override.spell_data=spell.1292065.proc_chance=0",
        "override.spell_data=spell.1292065.rppm=0",
    ],
    "plain": ["override.spell_data=effect.1317727.base_value=0"],
    "base": [],
}


def derive(binary, item):
    level = item["level"]["value"]
    (driver,) = item["spells"]
    if (item["item"]["id"], level, driver["spell"]["id"]) != (270165, 321, 1292065):
        raise ValueError("unexpected archived Keeper instance")
    spells = query(binary, level, [1292065, 1295582])
    equip, buff = spells[1292065], spells[1295582]
    if not all(
        token in equip
        for token in (
            "Real PPM         : 6\n",
            "Can Proc From Procs",
            "Scales with Casting Item's Level",
            "Secondary Rating (-7)",
            "Trigger Spell: 1295582",
            "Base Value: 20",
        )
    ) or not all(
        token in buff
        for token in ("12 seconds", "10 maximum", "Asynchronous Aura", "Rating: Haste")
    ):
        raise ValueError("unexpected Focus spell")
    # spell_data.cpp:382-400 applies the trinket combat-rating multiplier
    # to the item budget before multiplying by the driver coefficient.
    dbc = binary.parent / "dbc/generated"
    points = (dbc / "rand_prop_points.inc").read_text()
    value = one(points, rf"^  \{{ +{level}, [^{{]+\{{ ([\d.]+)f,")
    budget = unpack("f", pack("f", float(value)))[0]
    scale = (
        (dbc / "sc_scale_data.inc")
        .read_text()
        .split("__combat_ratings_mult_by_ilvl", 1)[1]
    )
    table = scale.split("// Trinket Multiplier", 1)[1].split("}", 1)[0]
    cr = float(re.findall(r"[\d.]+(?=,)", re.sub("//.*", "", table))[level - 1])
    scaled, coefficient = map(
        float, one(equip, r"Scaled Value: ([\d.]+) \(coefficient=([\d.]+)\)")
    )
    amount = coefficient * (budget * cr)
    if (
        (budget, cr, coefficient) != (317.656463623046875, 0.856210407, 0.44225)
        or not isclose(amount, scaled, abs_tol=0.00005)
        or f"Haste by {trunc(amount)} for 12 sec" not in driver["description"]
    ):
        raise ValueError("unexpected Keeper scaling")
    return amount


def rating(amount, stacks, overlap):
    # unique_gear_midnight.cpp:3901-3931, buff.cpp:3603-3615.
    return trunc(amount * stacks * (1.2 if overlap and stacks >= 2 else 1) + 0.001)


def trace(log, amount, overlap):
    """Verify all pre-end haste transitions, including asynchronous removals."""
    focus = [s for s in log.splitlines() if "focus_of_ulatek" in s and s[0].isdigit()]
    if not all(
        any(text in line for line in focus)
        for text in (
            "base=6.000 coeff=1.000",
            "scales=0 blp=enabled",
            "on action auto_attack_mh",
            "on action_proc Perfected Guillotine",
            "on action_proc Venomfang",
        )
    ):
        raise ValueError("unexpected RPPM or eligible hits")
    pending = deque()
    expiry = deque()
    peak = 0
    for line in focus:
        at = line.split()[0]
        ms = round(1000 * float(at))
        if "attempts to proc" in line and line.endswith(": 1"):
            pending.append(ms)
        if "Buff 'focus_of_ulatek'" not in line or ms >= 120000:
            continue
        before = len(expiry)
        if " gains Buff " in line:
            if not pending or not 0 < ms - pending.popleft() < 100:
                raise ValueError("unexpected application delay")
            expiry.append(ms + 12000)
        elif not expiry or expiry.popleft() != ms:
            raise ValueError("unexpected stack expiry")
        after = len(expiry)
        peak = max(peak, after)
        delta = rating(amount, after, overlap) - rating(amount, before, overlap)
        verb = "gains" if delta > 0 else "loses"
        if (
            f"{at} ArchiveSlayer {verb} {abs(delta):.2f} haste_rating (temporary)"
            not in log
        ):
            raise ValueError("unexpected haste transition")
    if peak < 2 or (expiry and expiry[0] < 120000):
        raise ValueError("incomplete focus trace")
    return peak


def summarize(mode, sample, full, consumes, amount):
    sim, reference = sample["sim"], full["sim"]
    (p,), (base,) = sim["players"], reference["players"]
    stats, control = p["collected_data"], base["collected_data"]
    dps = stats["dps"]
    if (
        sample["git_revision"] != "18428cd"
        or not sample["no_networking"]
        or sim["options"] != reference["options"]
        or sim["overrides"] != reference["overrides"]
        or any(
            p[k] != base[k]
            for k in ("gear", "race", "level", "specialization", "talents")
        )
        or any(p[k] != v for k, v in consumes.items())
        or stats["buffed_stats"] != control["buffed_stats"]
        or dps["count"] != FIGHTS
        or not 0 < dps["mean"] < float("inf")
    ):
        raise ValueError("unpaired native control")
    active = [b for b in p["buffs"] if b.get("spell") == 1295582]
    if len(active) != int(mode != "off"):
        raise ValueError("unexpected Focus activity")
    starts = repeats = uptime = stacks = 0
    if active:
        (buff,) = active
        bins = buff["stack_uptime"]["data"]
        if not isclose(buff["default_value"], amount) or len(bins) != 121 or bins[-1]:
            raise ValueError("unexpected Focus strength or timeline")
        starts = buff["start_count"]
        repeats = buff["refresh_count"]
        uptime = buff["uptime"]
        stacks = sum(bins) / 120
    return dict(
        case=mode,
        seed=SEED,
        fights=FIGHTS,
        seconds=120,
        dps=round(dps["mean"], 4),
        se=round(dps["mean_std_dev"], 4),
        starts=round(starts, 5),
        refreshes=round(repeats, 5),
        uptime_pct=round(uptime, 5),
        mean_stacks=round(stacks, 6),
    )


def simulate(binary, actor, commands, amount):
    reports = {}
    for mode, overrides in MODES.items():
        work = actor.parent / mode
        work.mkdir(exist_ok=True)
        cmd = [binary, actor, *commands.values(), *overrides]
        subprocess.run(
            [*cmd, *args(FIGHTS, SEED)],
            cwd=work,
            check=True,
            capture_output=True,
            timeout=300,
        )
        reports[mode] = json.loads((work / "report.json").read_bytes())
        if mode != "off":
            subprocess.run(
                [
                    *cmd,
                    "debug=1",
                    "output=trace.log",
                    "threads=1",
                    "iterations=1",
                    "max_time=120",
                    "fixed_time=1",
                    "vary_combat_length=0",
                    f"seed={SEED}",
                ],
                cwd=work,
                check=True,
                capture_output=True,
                timeout=90,
            )
            trace((work / "trace.log").read_text(), amount, mode == "base")
    return reports


def run(root, output):
    binary = Native.ENCHANTS.executable(root)
    Native.ENCHANTS.verify(binary)
    profile, items, consumes = archive()
    amount = derive(binary, items["trinket1"])
    rows = []
    for label, commands in (("default", {}), ("armory", armory_commands(items))):
        actor = root / "m81/keeper" / label / "archived.simc"
        actor.parent.mkdir(exist_ok=True, parents=True)
        actor.write_text(profile)
        reports = simulate(binary, actor, commands, amount)
        full = reports["base"]
        (player,) = full["sim"]["players"]
        if label == "default":
            baseline = full["sim"]
            gaps = validate(full, profile, items, consumes)["differences"]
        else:
            (original,) = baseline["players"]
            if baseline["options"] != full["sim"]["options"] or any(
                player[k] != original[k]
                for k in ("race", "level", "role", "talents", "specialization")
            ):
                raise ValueError("unmatched rating cohort")
            verify_changes(original["gear"], player["gear"], gaps, commands)
        for mode, report in reports.items():
            row = summarize(mode, report, full, consumes, amount)
            rows.append(dict(ratings=label, **row))
    write(output, rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=lambda s: Path(s).resolve())
    parser.add_argument("output", type=Path)
    run(**vars(parser.parse_args()))
