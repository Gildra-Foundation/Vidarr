"""Extract the rage-loop reference without giving simulation data to Rust."""

from concurrent.futures import ThreadPoolExecutor
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def sources(stats):
    for s in stats:
        yield s
        yield from sources(s.get("children", []))


def profile_args(native, extra):
    profile = ["tests/rage.simc"]
    if native:
        if any(s.startswith("actions") for s in extra):
            raise ValueError("Native APL must not override actions")
        profile = [
            s
            for s in Path(profile[0]).read_text().splitlines()
            if not s.startswith(("actions", "spec_talents="))
        ]
    return profile


def reference(
    case,
    *,
    extra=(),
    seed_offset=0,
    demise=False,
    native=False,
    trials=10000,
    unhinged=False,
    resources=False,
    euphoria=False,
    export_talents=False,
    equipped=False,
    voidclaw=False,
    lining=False,
):
    seconds, rating = case
    seed = 793000 + seconds + rating + seed_offset
    args = (
        []
        if not rating
        else [
            f"gear_{stat}_rating={rating}"
            for stat in ["crit", "haste", "mastery", "versatility"]
        ]
    )
    profile = profile_args(native, extra)
    if equipped:
        if rating or not native:
            raise ValueError(
                "Equipped controls require natural item ratings and native actions"
            )
        profile = [s for s in profile if not s.startswith("gear_")]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "fight.json"
        subprocess.run(
            [
                sys.argv[1],
                *profile,
                "debug=0",
                f"iterations={trials+1}",
                f"max_time={seconds}",
                f"seed={seed}",
                *args,
                *extra,
                f"json2={path}",
            ],
            stdout=subprocess.DEVNULL,
            check=True,
        )
        doc = json.loads(path.read_text())
    p = doc["sim"]["players"][0]
    d = p["collected_data"]["dps"]
    if (
        doc["git_revision"] != "18428cd"
        or doc["sim"]["options"]["seed"] != seed
        or d["count"] != trials
    ):
        raise ValueError(case)

    by_name = {s["name"]: s for s in sources(p["stats"])}

    # SimC omits a foreground action when only its Unhinged variant fired.
    if unhinged:
        for name in ("bloodthirst", "bloodbath"):
            if name not in by_name and name + "_bladestorm_unhinged" in by_name:
                by_name[name] = {
                    "num_executes": {"mean": 0.0},
                    "actual_amount": {"mean": 0.0},
                }

    def damage(*names):
        return sum(by_name[name]["actual_amount"]["mean"] for name in names) / seconds

    buffs = {b["name"]: b["uptime"] for b in p["buffs"]}
    result = dict(
        seconds=seconds,
        rating=rating,
        seed=seed,
        dps=d["mean"],
        se=d["mean_std_dev"],
        enrage=buffs["enrage"],
        rage=sum(g["rage"]["actual"] for g in p["gains"] if "rage" in g),
        rampages=by_name["rampage"]["num_executes"]["mean"],
        auto=damage("auto_attack_mh", "auto_attack_oh"),
        rampage=damage("rampage1", "rampage2", "rampage3", "rampage4"),
        bt=damage("bloodthirst", "bloodbath"),
        rb=damage(
            "raging_blow_mh", "raging_blow_oh", "crushing_blow_mh", "crushing_blow_oh"
        ),
        dot=damage("bloodbath_dot"),
    )

    if equipped:
        for key in (
            "devour_morsel",
            "rune_of_unleashed_fire",
            "rune_of_unleashed_fire_lingering",
            "guillotine",
            "perfected_guillotine",
            "venomfang",
            "venomfang_burst",
        ):
            action = by_name.get(key, {})
            result[key] = action.get("actual_amount", {}).get("mean", 0) / seconds
            # SimC also records a cancelled execution when clearing a live
            # poison at combat end. Compare only burst hits that landed.
            metric = (
                "num_direct_results" if key == "venomfang_burst" else "num_executes"
            )
            result[key + "_count"] = action.get(metric, {}).get("mean", 0)
        pre = p["collected_data"]["buffed_stats"]
        result.update(
            strength=pre["attribute"]["strength"],
            armor=pre["stats"]["armor"],
            tier_crit=buffs.get("fury_mid2_4pc_crit", 0),
            ratings=tuple(
                pre["stats"].get(k + "_rating", 0)
                for k in ("crit", "haste", "mastery", "versatility")
            ),
        )
        if ("voidclaw" in by_name) != voidclaw or (
            "arcanoweave_insight" in buffs
        ) != lining:
            raise ValueError("Unexpected item proc")
    if equipped:
        for name in (
            "genius_insight",
            "frenzied_focus",
            "masterful_hunt",
            "focused_hunt",
            "alnsight",
            "alnscorned_essence",
            "heart_of_ancient_hunger",
            "voracious_heart_of_ulatek",
            "movement",
            "devoured_strength",
            "venomcursed_ascendance",
            "venomcursed_critical_strike",
            "rune_of_masterful_cunning",
            "halazzis_rite",
            "janalais_rite",
            "akilzons_rite",
            "nalorakks_rite",
        ):
            b = next((b for b in p["buffs"] if b["name"] == name), {})
            result[name] = b.get("uptime", 0)
            result[name + "_starts"] = b.get("start_count", 0)
            result[name + "_refreshes"] = b.get("refresh_count", 0)
            result[name + "_stack"] = b.get("stack_uptime", {}).get("mean", 0)
    if lining:
        b = next(b for b in p["buffs"] if b["name"] == "arcanoweave_insight")
        result.update(
            insight=b["uptime"], starts=b["start_count"], refreshes=b["refresh_count"]
        )
    if voidclaw:
        result.update(
            voidclaw=damage("voidclaw"),
            glove_procs=by_name["voidclaw"]["num_executes"]["mean"],
        )
    if not export_talents and "rend_dot" in by_name:
        result["rend"] = damage("rend_dot")
    if export_talents:
        pre = p["collected_data"]["buffed_stats"]
        result.update(
            race=p["race"],
            strength=pre["attribute"]["strength"],
            crit_rating=pre["stats"]["crit_rating"],
            haste_rating=pre["stats"]["haste_rating"],
        )
        result.update(
            rend=damage("rend_dot") if "rend_dot" in by_name else 0,
            wild=buffs.get("wild_strikes", 0),
            swings=sum(
                by_name["auto_attack_" + h]["num_executes"]["mean"]
                for h in ("mh", "oh")
            ),
        )
        result.update(talents=p["talents"])
    if extra:
        result.update(
            raging=by_name["raging_blow"]["num_executes"]["mean"],
            crushing=by_name["crushing_blow"]["num_executes"]["mean"],
            hack=buffs.get("hack_and_slash", 0),
        )
    if "whirlwind" in by_name:
        result.update(
            whirlwind=damage(
                "whirlwind_mh_first",
                "whirlwind_oh_first",
                "whirlwind_mh_others",
                "whirlwind_oh_others",
            ),
            spins=by_name["whirlwind"]["num_executes"]["mean"],
        )
    if "execute" in by_name:
        sd = next((b for b in p["buffs"] if b["name"] == "sudden_death"), {})
        result.update(
            execute_mh=damage("execute_mainhand"),
            execute_oh=damage("execute_offhand"),
            executes=by_name["execute"]["num_executes"]["mean"],
            spent=p["collected_data"]["resource_lost"]["rage"]["mean"]
            - 80 * result["rampages"],
            sudden=sd.get("uptime", 0),
            procs=sd.get("start_count", 0) + sd.get("refresh_count", 0),
        )
    if "odyns_fury" in by_name:
        mh = by_name["odyns_fury_mh"]
        dot = (
            sum(
                bucket["fight_actual_amount"]["mean"]
                for bucket in mh["tick_results"].values()
            )
            / seconds
        )
        result.update(
            odyn_mh=damage("odyns_fury_mh") - dot,
            odyn_oh=damage("odyns_fury_oh"),
            odyn_dot=dot,
            odyn_casts=by_name["odyns_fury"]["num_executes"]["mean"],
            odyn_ticks=mh["num_ticks"]["mean"],
        )
    if "bladestorm" in by_name:
        bolt = by_name.get("storm_bolt")
        slayer = by_name.get("slayers_strike")
        result.update(
            blade_mh=damage("bladestorm_mh"),
            blade_oh=damage("bladestorm_oh"),
            storms=by_name["bladestorm"]["num_executes"]["mean"],
            hits=by_name["bladestorm_mh"]["num_direct_results"]["mean"],
            bolt=damage("storm_bolt") if bolt else 0,
            bolts=bolt["num_executes"]["mean"] if bolt else 0,
            slayer=damage("slayers_strike") if slayer else 0,
            slayer_hits=slayer["num_executes"]["mean"] if slayer else 0,
            executioner=buffs.get("executioner", 0),
        )
    if demise:
        if "bladestorm" not in by_name or "reap_the_storm_rampage" in by_name:
            rampage_reap = by_name.get("reap_the_storm_rampage")
            result.update(
                rampage_reap=damage("reap_the_storm_rampage") if rampage_reap else 0,
                rampage_reaps=(
                    rampage_reap["num_executes"]["mean"] if rampage_reap else 0
                ),
            )
            slayer = by_name["slayers_strike"]
            result.update(
                slayer=damage("slayers_strike"),
                slayer_hits=slayer["num_executes"]["mean"],
                executioner=buffs.get("executioner", 0),
            )
        reap = by_name.get("reap_the_storm_execute")
        result.update(
            imminent=buffs.get("imminent_demise", 0),
            reap=damage("reap_the_storm_execute") if reap else 0,
            reaps=reap["num_executes"]["mean"] if reap else 0,
        )
    if native:
        result.update(
            charge=damage("charge_impact"),
            charges=by_name["charge_impact"]["num_executes"]["mean"],
            bolt_hits=by_name["storm_bolt"]["num_direct_results"]["mean"],
        )
    if unhinged:
        for name in ["bloodthirst", "bloodbath"]:
            key = name + "_bladestorm_unhinged"
            result[key] = damage(key) if key in by_name else 0
            result[key + "_casts"] = (
                by_name[key]["num_executes"]["mean"] if key in by_name else 0
            )
        result.update(
            opportunist=buffs.get("opportunist", 0),
            regular_bt=by_name["bloodthirst"]["num_executes"]["mean"],
            regular_bb=by_name["bloodbath"]["num_executes"]["mean"],
        )
    if euphoria:
        result.update(
            frenzy=buffs.get("frenzy", 0.0), surge=buffs.get("surge_of_adrenaline", 0.0)
        )
        result.update(euphoria=buffs["violent_euphoria"])
        if "berserk" in buffs:
            result.update(berserk=buffs["berserk"], reck=buffs["recklessness"])
    if resources:
        gains = {g["name"]: g["rage"] for g in p["gains"] if "rage" in g}
        result.update(
            cap=p["collected_data"]["buffed_stats"]["resources"]["rage"],
            overflow=sum(g["overflow"] for g in gains.values()),
            refunds=gains.get("frothing_berserker", {}).get("actual", 0.0),
        )
    for key in ("gushing_wound", "deep_wounds", "bloodbath_dot"):
        result[key] = damage(key) if key in by_name else 0.0
    return result


if __name__ == "__main__":
    with ThreadPoolExecutor(3) as pool:
        rows = list(
            pool.map(reference, [(60, 0), (180, 0), (300, 0), (180, 250), (180, 550)])
        )
    writer = csv.DictWriter(sys.stdout, fieldnames=rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
