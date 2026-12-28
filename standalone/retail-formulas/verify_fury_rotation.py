"""External controls only. Never feed their measurements into the Rust model.

First save the CSV emitted by the independent Rust example fury_rotation.
Then run python3 verify_fury_rotation.py expected.csv > comparison.csv.
Use --heroes only with a CSV marked heroes=1. The default accepts old files
without that field or an explicit heroes=0. Hero controls report Lightning
Strike separately, removing its damage from each triggering ability.
Use --execute for fixed 15% health and execute_phase=1. Add --heroes to
include Lightning Strike on Execute or check Executioner's mean stacks.
Execute uses parent cast counts and includes the damage of both hands once.
"""

import argparse
import csv
from dataclasses import dataclass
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
EXECUTE_LIGHTNING = "lightning_strike_execute"
CRUSHING_LIGHTNING = "lightning_strike_crushing_blow"
SEED = 301901


def actions(branch, heroes=False, execute=False, *, extra=()):
    if branch not in BRANCHES:
        raise ValueError("unknown branch")
    allowed = (
        ATTACKS + extra + (("thunder_clap",) if heroes and branch == "thane" else ())
    )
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


@dataclass(frozen=True)
class ExecuteControl:
    """An independently pinned extra spec talent on the base Execute APL."""

    entry: int
    aura: str
    talents: str
    health: int
    slayer_entries: tuple[int, ...] = ()
    extra_auras: tuple[str, ...] = ()

    actions = ()
    attacks = ()
    damage_sources = ()

    @property
    def spec_entries(self):
        return (self.entry,)

    @property
    def hero_entries(self):
        return self.slayer_entries

    @property
    def auras(self):
        return (self.aura, *self.extra_auras)

    def validate(self, branch, heroes, execute):
        if (
            not execute
            or heroes != bool(self.slayer_entries)
            or (heroes and branch != "slayer")
        ):
            raise ValueError("spec control does not match the Execute action list")


def actor(profile, branch, heroes=False, execute=False, *, control=None):
    if branch not in BRANCHES:
        raise ValueError("unknown branch")
    race, stats, weapons = PROFILES[profile]

    def entries(tree):
        return "/".join(f"{e}:{rank}" for e, rank in tree.items())

    traits = CLASS | {112205: 1} if heroes and branch == "thane" else CLASS
    spec = SPEC.copy()
    if control:
        control.validate(branch, heroes, execute)
        traits = traits | getattr(control, "class_ranks", {})
        for entry in getattr(control, "exclude_spec", ()):
            del spec[entry]
        spec.update(dict.fromkeys(control.spec_entries, 1))
        spec.update(getattr(control, "spec_ranks", {}))
    extra = control.actions if control else ()
    attacks = control.attacks if control else ()
    priority = tuple(actions(branch, heroes, execute, extra=extra + attacks))
    if not set(attacks).issubset(a.split(",")[0] for a in priority):
        raise ValueError("missing replacement attacks in APL")
    if priority[: len(extra)] != extra or any(
        a.split(",")[0] in extra for a in priority[len(extra) :]
    ):
        raise ValueError("missing, reordered or duplicate cooldown actions in APL")
    hero = (
        dict.fromkeys(control.hero_entries, 1) if control and heroes else HEROES[branch]
    )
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
        f"spec_talents={entries(spec)}",
        *([f"hero_talents={entries(hero)}"] if heroes else []),
        *(f"gear_{name}={amount}" for name, amount in zip(STATS, stats, strict=True)),
        *(
            f"{slot}=blade_{slot},weapon=sword2h_3.6speed_{lo}min_{hi}max"
            for slot, (lo, hi) in zip(("main_hand", "off_hand"), weapons, strict=True)
        ),
        *(f"{key}=disabled" for key in CONSUMABLES),
        "actions.precombat=snapshot_stats",
        "actions.precombat+=/berserker_stance,toggle=on",
        "actions=auto_attack,sync_weapons=1",
        *(f"actions+=/{a}" for a in priority),
    ]
    if execute or control:
        # This is an option on the enemy, not on the active warrior.
        health = control.health if control else 15
        lines.extend(
            [
                f"enemy=execute_target_{health}",
                f"enemy_fixed_health_percentage={health}",
            ]
        )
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


def verify_actor(p, profile, branch, heroes=False, *, control=None):
    race, stats, weapons = PROFILES[profile]
    talents = HERO_TALENTS[branch] if heroes else TALENTS
    check(
        p,
        name=f"{profile}_{branch}",
        race=race,
        level=90,
        role="attack",
        specialization="Fury Warrior",
        talents=control.talents if control else talents,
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
    if control:
        names.update(control.auras)
    uptime = {buff["name"]: buff["uptime"] / 100 for buff in p["buffs"]}
    if (
        set(uptime) != names
        or len(uptime) != len(p["buffs"])
        or any(not 0 <= value <= 1 for value in uptime.values())
    ):
        raise ValueError("unexpected buff or uptime")
    return uptime


def executioner_stacks(player, seconds):
    # SimC buff.cpp::update_stack_uptime_array accumulates stack-seconds.
    # The array mean includes a possibly empty bucket at the time limit.
    # Use only aggregate statistics, normalizing by actual fight length.
    (aura,) = [buff for buff in player["buffs"] if buff["name"] == "executioner"]
    check(aura, spell=445584)
    timeline = aura["stack_uptime"]
    stacks = timeline["mean"] * len(timeline["data"]) / seconds
    uptime = aura["uptime"] / 100
    if not (
        0 < uptime <= 1
        and uptime - 1e-8 <= stacks <= 5 * uptime + 1e-8
        and 0 <= timeline["min"] <= timeline["mean"] <= timeline["max"] <= 5 + 1e-8
    ):
        raise ValueError("invalid Executioner stack uptime")
    return stacks


def verify_execute(parent, lightning):
    # sc_warrior.cpp execute_fury_t. Background children carry the hits,
    # while num_executes on the 5308 parent counts the decisions.
    check(parent, id=5308)
    children = parent["children"]
    hits = {hit["name"]: hit for hit in children}
    expected = {"execute_mainhand": 280849, "execute_offhand": 163558}
    if lightning:
        expected[EXECUTE_LIGHTNING] = 435791
    if len(children) != len(expected) or hits.keys() != expected.keys():
        raise ValueError("unexpected Execute children")
    for name, spell in expected.items():
        check(hits[name], id=spell)
    if not (
        parent["num_executes"]["mean"] > 0
        and all(hit["compound_amount"] > 0 for hit in children)
        and isclose(
            sum(hit["compound_amount"] for hit in children), parent["compound_amount"]
        )
    ):
        raise ValueError("invalid Execute damage or cast count")


def reference(
    report, profile, branch, n, seconds, heroes=False, execute=False, *, control=None
):
    if control:
        control.validate(branch, heroes, execute)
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
    if execute or control:
        health = control.health if control else 15
        check(target, name=f"execute_target_{health}")
    check(target["collected_data"]["buffed_stats"]["stats"], armor=1470)
    (p,) = s["players"]
    uptime = verify_actor(p, profile, branch, heroes, control=control)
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
    additional = control.damage_sources if control else ()
    available = set(HANDS + ATTACKS + additional)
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
    expected = available | {"berserker_stance", "bloodthirst_heal"}
    if control:
        expected.update(control.actions)
        expected.update(getattr(control, "background_actions", ()))
    if set(by_name) != expected or len(by_name) != len(p["stats"]):
        raise ValueError(
            f"unexpected action set, missing {expected - by_name.keys()}, extra {by_name.keys() - expected}"
        )
    if execute:
        verify_execute(by_name["execute"], heroes and branch == "thane")
    if not isclose(
        sum(by_name[a]["compound_amount"] for a in available) / seconds, mean
    ):
        raise ValueError("damage accounting mismatch")
    values = dict(simc_dps=mean, simc_se=se, simc_enrage_fraction=uptime["enrage"])
    damage = {name: by_name[name]["compound_amount"] for name in available}
    if heroes:
        values["simc_executioner_fraction"] = uptime.get("executioner", 0.0)
        lightning = LIGHTNING
        if "thunder_blast" in additional:
            lightning += ("lightning_strike_thunder_blast",)
        if "crushing_blow" in additional:
            lightning += (CRUSHING_LIGHTNING,)
        if execute:
            lightning += (EXECUTE_LIGHTNING,)
            values["simc_executioner_mean_stacks"] = (
                executioner_stacks(p, seconds) if branch == "slayer" else 0.0
            )
        additional += ("slayers_strike", "thunder_clap", *lightning)
        if branch == "thane":
            # Never include these procs both in the parent and as a separate hit.
            for child in lightning:
                parent = child.removeprefix("lightning_strike_")
                (proc,) = [v for v in by_name[parent]["children"] if v["id"] == 435791]
                check(proc, name=child)
                by_name[child] = proc
                damage[child] = proc["compound_amount"]
                damage[parent] -= damage[child]
    if execute:
        additional += ("execute",)
    for name in HANDS + ATTACKS + additional:
        amount = damage.get(name, 0.0)
        count = by_name[name]["num_executes"]["mean"] if name in damage else 0.0
        if not (0 <= amount < float("inf") and 0 <= count < float("inf")):
            raise ValueError(f"invalid action totals for {name}")
        values[f"simc_{name}_per_s"] = count / seconds
        values[f"simc_{name}_dps"] = amount / seconds
    return values


def predictions(stream, heroes=False, execute=False):
    reader = csv.DictReader(stream)
    names = reader.fieldnames or []
    if set(names) & {"cold_steel", "bloodborne"} or any(
        name.startswith("gushing_") for name in names
    ):
        raise ValueError("Cold Steel requires its dedicated verifier")
    if set(names) & {"ragedrinker", "scent_of_blood"}:
        raise ValueError("Blood talents require their dedicated verifier")
    if set(names) & {"barbaric_training", "crushing_force"}:
        raise ValueError("Strike passives require their dedicated verifier")
    if set(names) & {"thunder_blast", "flashing_skies", "snap_induction"}:
        raise ValueError("Thunder Blast requires its dedicated verifier")
    if set(names) & {"recklessness", "avatar"}:
        raise ValueError("cooldowns require their dedicated verifier")
    if any(name.startswith("wounds_") for name in names):
        raise ValueError("Deep Wounds requires its dedicated verifier")
    if any(name.startswith("sd_") for name in names):
        raise ValueError("Sudden Death requires its dedicated verifier")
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


def verify_binary(binary):
    with binary.open("rb") as f:
        if file_digest(f, "sha256").hexdigest() != PIN:
            raise ValueError("expected the pinned M70 executable")


def compare(expected, binary, n, seconds, heroes=False, execute=False):
    verify_binary(binary)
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
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Require execute_phase=1 at fixed 15%% target health",
    )
    parser.add_argument(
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
