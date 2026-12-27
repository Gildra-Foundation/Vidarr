"""External controls only. Never feed their measurements into the Rust model.

First save the CSV emitted by the independent Rust example fury_rotation.
Then run python3 verify_fury_rotation.py expected.csv > comparison.csv.
Use --heroes only with a CSV marked heroes=1. The default accepts old files
without that field or an explicit heroes=0. Hero controls report Lightning
Strike separately, removing its damage from Raging Blow and Thunder Clap.
Use --execute for the base talents at fixed 15% health and execute_phase=1.
Execute uses parent cast counts and includes the damage of both hands once.
"""

import argparse
import csv
from hashlib import file_digest, sha256
import json
from math import isclose, isfinite
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent
SIMC = ROOT.parents[2] / "m70/simc/engine/simc"
PIN = "8296b7d978824772d3c218d36038adc358403fb8df8103028395d29e1b815e8e"
PROFILES = {
    "low": ("pandaren", (1300, 600, 1000, 1000, 100), ((300, 420), (270, 378))),
    "high": ("dwarf", (2100, 1000, 1170, 1000, 260), ((450, 630), (360, 504))),
}
BRANCHES = ("slayer", "thane")
CLASS = {112182: 1, 112216: 1}
SPEC = {
    112261: 1,
    112265: 1,
    112259: 1,
    112277: 1,
    112268: 1,
    112299: 2,
    112255: 1,
    112272: 1,
    119112: 1,
}
STATS = (
    "strength",
    "crit_rating",
    "haste_rating",
    "mastery_rating",
    "versatility_rating",
)
ATTACKS = ("bloodthirst", "raging_blow", "rampage", "whirlwind")
HEROES = {"slayer": {117411: 1}, "thane": {117400: 1, 117413: 1, 117389: 1}}
LIGHTNING = ("lightning_strike_raging_blow", "lightning_strike_thunder_clap")
HERO_ATTACKS = ("slayers_strike", "thunder_clap", *LIGHTNING)
SEED = 301901


def check_mode(heroes, execute):
    if heroes and execute:
        raise ValueError("the execute phase requires the base talents")


def actions(branch, heroes=False, execute=False):
    check_mode(heroes, execute)
    if branch not in BRANCHES:
        raise ValueError("unknown branch")
    allowed = ATTACKS + (("thunder_clap",) if heroes and branch == "thane" else ())
    if execute:
        allowed += ("execute",)
    with (ROOT / "apl.tsv").open() as stream:
        for r in csv.DictReader(stream, delimiter="\t"):
            if r["spec"] == "72" and r["list"] == branch and r["action"] in allowed:
                yield r["action"] + ("," + r["options"] if r["options"] != "-" else "")


# Defensive Stance is freely granted even when omitted. Set then clear it:
# allocate_trait ignores rank 0 unless it is replacing an existing entry.
TALENTS = "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAAYAAYMGGbDDGgBAAAAAQAIAAAAAAAAAA"
# The two starter entries are both encoded in all three talent strings.
# Only the selected branch is active (123389 Slayer or 123392 Thane).
HERO_TALENTS = {
    "slayer": "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAAYAAYMGGbDDGgBAAAAAQAIAsBAAAAAAAA",
    "thane": "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAYADAAjxwYbYwAMAAAAYBABgMAWAAAAAAAAA",
}
CONSUMABLES = ("potion", "flask", "food", "augmentation", "temporary_enchant")
REACTION = ("mean", "stddev", "offset", "nu", "max")
HANDS = ("auto_attack_mh", "auto_attack_oh")
CASES = [(p, b) for p in PROFILES for b in BRANCHES]


def actor(profile, branch, heroes=False, execute=False):
    race, stats, weapons = PROFILES[profile]

    def entries(tree):
        return "/".join(f"{e}:{rank}" for e, rank in tree.items())

    traits = CLASS | {112205: 1} if heroes and branch == "thane" else CLASS
    lines = [
        f"warrior={profile}_{branch}",
        "spec=fury",
        "level=90",
        f"race={race}",
        "role=attack",
        "position=back",
        "world_lag=0",
        "world_lag_stddev=0",
        *(f"reaction_time_{key}=0" for key in REACTION),
        f"class_talents={entries(traits)}/114644:1/114644:0",
        f"spec_talents={entries(SPEC)}",
        *([f"hero_talents={entries(HEROES[branch])}"] if heroes else []),
        *(f"gear_{name}={amount}" for name, amount in zip(STATS, stats, strict=True)),
        *(
            f"{slot}=blade_{slot},weapon=sword2h_3.6speed_{lo}min_{hi}max"
            for slot, (lo, hi) in zip(("main_hand", "off_hand"), weapons, strict=True)
        ),
        *(f"{key}=disabled" for key in CONSUMABLES),
        "actions.precombat=snapshot_stats",
        "actions.precombat+=/berserker_stance,toggle=on",
        "actions=auto_attack,sync_weapons=1",
        *(f"actions+=/{a}" for a in actions(branch, heroes, execute)),
    ]
    if execute:
        # This is an option on the enemy, not on the active warrior.
        lines.extend(["enemy=execute_target_15", "enemy_fixed_health_percentage=15"])
    return "\n".join(lines) + "\n"


def settings(n, seconds):
    # The first iteration initializes SimC and is absent from the sample.
    return dict(
        iterations=n + 1,
        max_time=seconds,
        desired_targets=1,
        vary_combat_length=0,
        fixed_time=1,
        optimal_raid=0,
        threads=1,
        deterministic=0,
        seed=SEED,
        fight_style="Patchwerk",
        gcd_lag=0,
        gcd_lag_stddev=0,
        queue_lag=0,
        queue_lag_stddev=0,
        channel_lag=0,
        channel_lag_stddev=0,
        default_aura_delay=0,
        default_aura_delay_stddev=0,
        world_lag=0,
        world_lag_stddev=0,
        reaction_time=0,
    )


def native(binary, text, n, seconds):
    with TemporaryDirectory() as work:
        (Path(work) / "actor.simc").write_text(text)
        flags = settings(n, seconds)
        for key in ("world_lag", "world_lag_stddev"):
            flags[f"default_{key}"] = flags.pop(key)
        result = subprocess.run(
            [
                binary,
                "actor.simc",
                *(f"{k}={v}" for k, v in flags.items()),
                "target_level=93",
                "calculate_scale_factors=0",
                "report_details=1",
                "json=report.json,version=2,full_states=0",
            ],
            cwd=work,
            capture_output=True,
            timeout=240,
            text=True,
        )
        if result.returncode:
            raise ValueError((result.stderr + result.stdout)[-1400:])
        return json.loads((Path(work) / "report.json").read_bytes())


def check(row, **expected):
    for key, value in expected.items():
        if row.get(key) != value:
            raise ValueError(f"Unexpected {key} {row.get(key)!r}, expected {value!r}")


def verify_actor(p, profile, branch, heroes=False):
    race, stats, weapons = PROFILES[profile]
    check(
        p,
        name=f"{profile}_{branch}",
        race=race,
        level=90,
        role="attack",
        specialization="Fury Warrior",
        talents=HERO_TALENTS[branch] if heroes else TALENTS,
        world_lag=0,
        world_lag_stddev=0,
        brain_lag=0,
        brain_lag_stddev=0,
        **{f"reaction_{k}": 0 for k in REACTION},
        **dict.fromkeys(CONSUMABLES, "disabled"),
    )
    sheet = p["collected_data"]["buffed_stats"]
    strength = stats[0] + {"pandaren": 620, "dwarf": 622}[race]
    check(sheet["attribute"], strength=strength)
    check(
        sheet["stats"],
        attack_power=strength,
        **dict(zip(STATS[1:], stats[1:], strict=True)),
    )
    if sheet["stats"].get("armor", 0) or set(p["gear"]) != {"main_hand", "off_hand"}:
        raise ValueError("unexpected armor or equipment")
    for slot, (lo, hi) in zip(("main_hand", "off_hand"), weapons, strict=True):
        item = p["gear"][slot]
        check(item, item_class=2, item_subclass=8, gildra_no_item_effects=True)
        check(item["gildra_weapon"], speedSeconds=3.6, minDamage=lo, maxDamage=hi)
    (stance,) = p["buffs_constant"]
    check(stance, name="berserker_stance", uptime=100)
    names = {"enrage", "executioner"} if heroes and branch == "slayer" else {"enrage"}
    uptime = {buff["name"]: buff["uptime"] / 100 for buff in p["buffs"]}
    if (
        set(uptime) != names
        or len(uptime) != len(p["buffs"])
        or any(not 0 <= value <= 1 for value in uptime.values())
    ):
        raise ValueError("unexpected buff or uptime")
    return uptime


def verify_execute(parent):
    # sc_warrior.cpp execute_fury_t. Background children carry the hits,
    # while num_executes on the 5308 parent counts the decisions.
    check(parent, id=5308)
    children = parent["children"]
    hits = {hit["name"]: hit for hit in children}
    if len(children) != 2 or set(hits) != {"execute_mainhand", "execute_offhand"}:
        raise ValueError("unexpected Execute hands")
    check(hits["execute_mainhand"], id=280849)
    check(hits["execute_offhand"], id=163558)
    if not (
        parent["num_executes"]["mean"] > 0
        and all(hit["compound_amount"] > 0 for hit in children)
        and isclose(
            sum(hit["compound_amount"] for hit in children), parent["compound_amount"]
        )
    ):
        raise ValueError("invalid Execute damage or cast count")


def reference(report, profile, branch, n, seconds, heroes=False, execute=False):
    check_mode(heroes, execute)
    check(report, git_revision="18428cd", no_networking=True)
    s = report["sim"]
    check(s["options"], **settings(n, seconds))
    dbc = s["options"]["dbc"]
    check(dbc, version_used="Live")
    check(dbc["Live"], wow_version="12.1.0.69587")
    if s["overrides"] or s["sim_auras"]:
        raise ValueError("unexpected raid modifiers")
    (target,) = s["targets"]
    check(target, level=93)
    if execute:
        check(target, name="execute_target_15")
    check(target["collected_data"]["buffed_stats"]["stats"], armor=1470)
    (p,) = s["players"]
    uptime = verify_actor(p, profile, branch, heroes)
    data = p["collected_data"]
    check(data["fight_length"], count=n, min=seconds, max=seconds)
    check(data["dps"], count=n)
    mean = data["dps"]["mean"]
    se = data["dps"]["mean_std_dev"]
    if not (0 < mean < float("inf") and 0 <= se < float("inf")):
        raise ValueError("invalid DPS statistics")
    # Inspect only aggregate statistics. SimC's compound damage already
    # includes child attacks, e.g. Raging Blow's two hands.
    by_name = {r["name"]: r for r in p["stats"]}
    available = set(HANDS + ATTACKS)
    if branch == "thane":
        available.remove("whirlwind")
    if heroes:
        available.add("slayers_strike" if branch == "slayer" else "thunder_clap")
    if execute:
        available.add("execute")
        # SimC omits unused actions. Slayer can spend all rage on Execute
        # without casting Rampage. The total must still reconcile below.
        if branch == "slayer" and "rampage" not in by_name:
            available.remove("rampage")
    if set(by_name) != available | {"berserker_stance", "bloodthirst_heal"} or len(
        by_name
    ) != len(p["stats"]):
        raise ValueError("unexpected action set")
    if execute:
        verify_execute(by_name["execute"])
    if not isclose(
        sum(by_name[a]["compound_amount"] for a in available) / seconds, mean
    ):
        raise ValueError("damage accounting mismatch")
    values = dict(simc_dps=mean, simc_se=se, simc_enrage_fraction=uptime["enrage"])
    damage = {name: by_name[name]["compound_amount"] for name in available}
    if heroes:
        values["simc_executioner_fraction"] = uptime.get("executioner", 0.0)
        if branch == "thane":
            # Never include these procs both in the parent and as a separate hit.
            for child in LIGHTNING:
                parent = child.removeprefix("lightning_strike_")
                (proc,) = [v for v in by_name[parent]["children"] if v["id"] == 435791]
                check(proc, name=child)
                by_name[child] = proc
                damage[child] = proc["compound_amount"]
                damage[parent] -= damage[child]
    additional = HERO_ATTACKS if heroes else ()
    if execute:
        additional = ("execute",)
    for name in HANDS + ATTACKS + additional:
        amount = damage.get(name, 0.0)
        count = by_name[name]["num_executes"]["mean"] if name in damage else 0.0
        if not (0 <= amount < float("inf") and 0 <= count < float("inf")):
            raise ValueError(f"invalid action totals for {name}")
        values[f"simc_{name}_per_s"] = count / seconds
        values[f"simc_{name}_dps"] = amount / seconds
    return values


def predictions(stream, heroes=False, execute=False):
    check_mode(heroes, execute)
    reader = csv.DictReader(stream)
    names = reader.fieldnames or []
    if len(set(names)) != len(names) or not {"profile", "branch", "dps"}.issubset(
        names
    ):
        raise ValueError("expected profile,branch,dps")
    results = {}
    for row in reader:
        key = row["profile"], row["branch"]
        if row.get("heroes", "0") != str(int(heroes)):
            raise ValueError(f"hero mode mismatch for {key}")
        if row.get("execute_phase", "0") != str(int(execute)):
            raise ValueError(f"execute phase mismatch for {key}")
        dps = float(row["dps"] or "nan")
        if key not in CASES or key in results or not isfinite(dps) or dps <= 0:
            raise ValueError(f"invalid prediction for {key}")
        results[key] = dps
    if set(results) != set(CASES):
        raise ValueError("expected both branches on both profiles")
    return results


def compare(expected, binary, n, seconds, heroes=False, execute=False):
    check_mode(heroes, execute)
    with binary.open("rb") as f:
        if file_digest(f, "sha256").hexdigest() != PIN:
            raise ValueError("expected the pinned M70 executable")
    for profile, branch in CASES:
        text = actor(profile, branch, heroes, execute)
        observed = reference(
            native(binary, text, n, seconds),
            profile,
            branch,
            n,
            seconds,
            heroes,
            execute,
        )
        dps = expected[profile, branch]
        yield dict(
            profile=profile,
            branch=branch,
            dps=dps,
            error_pct=100 * (dps / observed["simc_dps"] - 1),
            **observed,
            n=n,
            seconds=seconds,
            seed=SEED,
            actor_sha256=sha256(text.encode()).hexdigest(),
            **({"heroes": 1} if heroes else {}),
            **({"execute_phase": 1} if execute else {}),
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("predictions", type=Path)
    parser.add_argument("--simc", type=Path, default=SIMC)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--execute",
        action="store_true",
        help="Require execute_phase=1 at fixed 15%% target health",
    )
    mode.add_argument(
        "--heroes", action="store_true", help="Require a hero prediction set"
    )
    parser.add_argument("--iterations", type=int, default=300)
    parser.add_argument("--seconds", type=int, default=1200)
    args = parser.parse_args()
    if args.iterations < 2 or not 900 <= args.seconds <= 1800:
        parser.error("need at least two iterations, 900–1800 seconds")
    with args.predictions.open() as f:
        expected = predictions(f, args.heroes, args.execute)
    rows = list(
        compare(
            expected,
            args.simc.resolve(),
            args.iterations,
            args.seconds,
            args.heroes,
            args.execute,
        )
    )
    out = csv.DictWriter(sys.stdout, fieldnames=rows[0], lineterminator="\n")
    out.writeheader()
    out.writerows(rows)
