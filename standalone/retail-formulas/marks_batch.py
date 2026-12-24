"""Fresh SimC DPS samples for Marksmanship with auto shots and uneven ratings."""

import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile

RATINGS = [
    (700, 800, 550, 350),
    (950, 550, 550, 350),
    (450, 1050, 550, 350),
    (700, 550, 800, 350),
    (700, 800, 300, 600),
    (300, 1500, 300, 300),
]
N = 5000


PASSIVES = {
    "obsidian": (
        "128380:1",
        "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMMssYYYYAGwAAAAAAAAAPwAA",
    ),
    "eagle": (
        "137506:1",
        "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMMswwwwAMgBAAAAAAAAegBG",
    ),
    "avian": (
        "128710:1",
        "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMMswwwwAMLwAAAAAAAAAPwAA",
    ),
    "unmatched1": (
        "128370:1",
        "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMPghFGGGGgBMAAAAAAAAwDMA",
    ),
    "unmatched2": (
        "128370:2",
        "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMjhFGGGGgBMAAAAAAAAwDMA",
    ),
    "passives": (
        "128380:1/137506:1/128710:1/128370:2",
        "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMjhlFDDDDwsADAAAAAAAA8ADMA",
    ),
}
MODS = {k: v[1] for k, v in PASSIVES.items()}
MID2_CLASS = (
    "precision_strikes:1/"
    "rejuvenating_wind:1/"
    "serrated_tips:2/"
    "unnatural_causes:1/"
    "specialized_arsenal:1/"
    "lone_survivor:1/"
    "tar_trap:1/"
    "disruptive_rounds:1/"
    "trigger_finger:2/"
    "natural_mending:2/"
    "counter_shot:1/"
    "pathfinding:1/"
    "padded_armor:1/"
    "keen_eyesight:2/"
    "posthaste:1/"
    "born_to_be_wild:2/"
    "misdirection:1/"
    "hunters_avoidance:1/"
    "improved_aspect_of_the_turtle:1/"
    "intimidation:1/"
    "scouts_instincts:1/"
    "improved_aspect_of_the_cheetah:1/"
    "catlike_reflexes:1/"
    "touch_of_grass:2/"
    "binding_shot:1/"
    "horsehair_tether:1/"
    "combat_experience:1/"
    "guardians_hide:1"
)


BASE_FINISH = {
    "bullseye": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYstMzMjZmZmZBzygZAAAAGAAAAmZbGD",
    "master": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYstMzMzMzMzYBzygZAAAAGAAAAmZbGD",
    "both_procs": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYstMzMzMzMzMLYWGMDAAAwAAAAwMbzYA",
    "mid2_class": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAmxMmZxMmZGzgx0MGM2WmZmZmZmZmFmZZwMAAgxMzYAAbwAsxMbzYA",
}
HERO = {
    "lunar_calling": "C4PAAAAAAAAAAAAAAAAAAAAAAAYAQAIgNAAAAAAAAwMmxMLmxMzYGMmmxgx2yMzMzMzMzswMLDmBAAMmZGDAYDGgNmZbGD",
    "arcane_talons": "C4PAAAAAAAAAAAAAAAAAAAAAAAAMQAIgNAAAAAAAAwMmxMLmxMzYGMmmxgx2yMzMzMzMzswMLDmBAAMmZGDAYDGgNmZbGD",
    "cant_miss_wont_miss": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACAxgNAAAAAAAAwMmxMLmxMzYGMmmxgx2yMzMzMzMzswMLDmBAAMmZGDAYDGgNmZbGD",
    "invigorating_pulse": "C4PAAAAAAAAAAAAAAAAAAAAAAAAYQAIgNAAAAAAAAwMmxMLmxMzYGMmmxgx2yMzMzMzMzswMLDmBAAMmZGDAYDGgNmZbGD",
    "stalk_and_strike": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAmxMmZxMmZGzgx0MGM2WmZmZmZmZmFmZZwMAAgxMzYAgtNYA2YmtZMA",
    "conditioning": "C4PAAAAAAAAAAAAAAAAAAAAAAAAAiFgA2AAAAAAAAAzYGzsYGzMjZwYaGDGbLzMzMzMzMzCzsMYGAAwYmZMAgNYA2YmtZMA",
    "dont_look_back": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACAZgNAAAAAAAAwMmxMLmxMzYGMmmxgx2yMzMzMzMzswMLDmBAAMmZGDAYDGgNmZbGD",
    "hero_seven": "C4PAAAAAAAAAAAAAAAAAAAAAAAYgZQsAkZwGAAAAAAAAYGzYmFzYmZMDGTzYwYbZmZmZmZmZWYmlBzAAAGzMjBA22gBYjZ2mxA",
}
STARS = {
    "stargazer": "C4PAAAAAAAAAAAAAAAAAAAAAAwCMwMIWAyMYDAAAAAAAAMjZMziZMzMmBjpZMYstMzMzMzMzMLMzygZAAAjZmxAAbbwAsxMbzYA"
}
MOON = {
    "moons_blessing": "C4PAAAAAAAAAAAAAAAAAAAAAAwCMwMGxCQmBbAAAAAAAAgZMjZWMjZmxMYMNjBjtlZmZmZmZmZhZWGMDAAYMzMGAYbDGgNmZbGD"
}
STORM = {
    "lunar_storm": "C4PAAAAAAAAAAAAAAAAAAAAAAwCMwMGNWAyMYDAAAAAAAAMjZMziZMzMmBjpZMYstMzMzMzMzMLMzygZAAAjZmxAAbbwAsxMbzYA"
}
ARMAMENTS = {
    "sanctified_armaments": "C4PAAAAAAAAAAAAAAAAAAAAAAwCMwMGNWGQmBbAAAAAAAAgZMjZWMjZmxMYMNjBjtlZmZmZmZmZhZWGMDAAYMzMGAYbDGgNmZbGD"
}
CHAKRAM = {
    "moonlight_chakram": "C4PAAAAAAAAAAAAAAAAAAAAAAwCMwMGNWGQmBbAAAAAAAAgZMjZWMjZmxMYMNjBjtlZmZmZmZmZhZWGMDAAYMzMGAGbbwAsxMbzYA",
    "radiant_edge": "C4PAAAAAAAAAAAAAAAAAAAAAAwCMwMGNWGQmBbAAAAAAAAgZMjZWMjZmxMYMNjBjtlZmZmZmZmZhZWGMDAAYMzMGAzYbDGgNmZbGD",
}
RUNES = "136822:1/136819:1/136817:1/136818:1/136814:1"
OMNIUM = {"omnium": CHAKRAM["radiant_edge"]}
WITH_CHAKRAM = CHAKRAM | OMNIUM
WITH_ARMAMENTS = ARMAMENTS | WITH_CHAKRAM
WITH_STORM = STORM | WITH_ARMAMENTS
WITH_MOON = MOON | WITH_STORM
WITH_STARS = STARS | WITH_MOON
FINISH = BASE_FINISH | HERO | WITH_STARS
BLEEDS = (
    "master",
    "both_procs",
    "mid2_class",
    *HERO,
    *WITH_STARS,
)

VOLUME = {
    "small1": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYstMzMjZegZAmlBDAAAgBAAAgZ2mxA",
    "small2": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYstMzMjZmZAmlBDAAAgBAAAgZ2mxA",
    "volume": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYstMzMjZmZAmlBzAAAAMAAAAMz2MG",
    "frenzy": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYstMzMjZmZGwsMYGAAAgBAAAgZ2mxA",
    "tenacious": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYstMzMjZmZGLYWGMDAAAwAAAAwMbzYA",
}
VISION = {
    "vision": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYstMDjZMDwsMYAAAAMAAAAMz2MG",
    "bullet": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYstMzYMjZAmlBDAAAgBAAAgZ2mxA",
    "pierce": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYstMzMjZMDwsMYAAAAMAAAAMz2MG",
}
VOLLEY = {
    "volley": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYYxwYGzAMLDGAAAADAAAAzsNjB",
    "salvo": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYYZGGzYGgZZwAAAAYAAAAYmtZMA",
}
KILL = {
    "kill": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMALGGGzAMLDGAAAADAAAAzsNjB",
    "quick": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMALGGzYGgZZwAAAAYAAAAYmtZMA",
}
EXPLOSIVE = {
    "explosive": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMALGGGzAMLDGAAAAAAAAYGGD",
    "detonation": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMALGGGzAMLDGAAAAAAAAYGzYA",
    "unstable": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMALGGGzAMLDGAAAAAAAAYmtZMA",
}
AIM = {
    "aim2a": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMjhlFDDjZAmlBDAAAAAAAAcBDMA",
    "aim2b": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMjhlFDDjZAmlBDAAAAAAAA8BDMA",
    "aim3": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMjhlFDDjZAmlBDAAAAAAAAMDMA",
    "aim_mid": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMALGGGzAMLDGAAAAAAAAYGYA",
    "aim_base": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMALGGGzAMGMAAAAAAAAwMwA",
}
QUIVER = {
    "quiver": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMzMssYYYYwwsMYAAAAAAAAgHYgB",
    "quiver_fire": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMzMssYYYMDGmlBDAAAAAAAA8ADMA",
}
FIRE = {
    "fire": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMjhlFDDjZAmlBDAAAAAAAA8ADMA",
    "fire_aim": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMjhlFDDjZwwsMYAAAAAAAAgHYgB",
}
RESETS = {
    "focused": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMjhlFDDDDGmFYAAAAAAAAgHYgB",
    "surging": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMjhlFDDDDwsMYAAAAAAAAgHYgB",
    "resets": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMjhlFDDDDGmlBDAAAAAAAA8ADMA",
}
CALLING = (
    {b: AIM[b] for b in ("aim2a", "aim2b", "aim3")}
    | QUIVER
    | FIRE
    | RESETS
    | MODS
    | {
        "calling": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMMswwwwAMgBAAAAAAAAegBA"
    }
)
WITH_VOLLEY = VOLLEY | VISION | VOLUME | FINISH
EXECUTE = KILL | WITH_VOLLEY
WITH_EXPLOSIVE = EXPLOSIVE | EXECUTE
TENSILE = (
    EXECUTE
    | EXPLOSIVE
    | AIM
    | CALLING
    | {
        "tensile": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMMghhhBYADAAAAAAAA8ADA"
    }
)
TRUESHOT = TENSILE | {
    "trueshot": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMMgBMMADYAAAAAAAAgHYAA"
}
LOCK = TRUESHOT | {
    "lock": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIgBMghBYADAAAAAAAA8ADA"
}
EXTRA = {
    "no_scope": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIgBMghBAAAAAAAAAA8ADA",
    "unload": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIgBMghBYAAAAAAAAAgHAA",
    "both": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIgBMghBYAAAAAAAAAgHYAA",
}
RAPID = {
    "rapid": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIgBMghBAAAAAAAAAAAA",
    "take_aim": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIgBMghBAAAAAAAAAA8AAA",
}
SENTINEL = {
    "precise": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIAAghBAAAAAAAAAAAA",
    "critical": "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIgBAMMAAAAAAAAAAAAA",
}


CHANNELS = RAPID | EXTRA | LOCK
BUILDS = SENTINEL | CHANNELS


def controls(args):
    groups = {
        "--omnium": (OMNIUM, 308000000),
        "--chakram": (CHAKRAM, 303000000),
        "--armaments": (ARMAMENTS, 299000000),
        "--storm": (STORM, 295000000),
        "--moon": (MOON, 291000000),
        "--stars": (STARS, 287000000),
        "--hero-seven": (HERO, 282000000),
        "--mid2-class": ({"mid2_class": FINISH["mid2_class"]}, 280000000),
        "--finish": (
            {k: v for k, v in BASE_FINISH.items() if k != "mid2_class"},
            270000000,
        ),
        "--volume": (VOLUME, 260000000),
        "--vision": (VISION, 250000000),
        "--volley": (VOLLEY, 240000000),
        "--kill": (KILL, 230000000),
        "--explosive": (EXPLOSIVE, 210000000),
        "--aim": (AIM, 180000000),
        "--quiver": (QUIVER, 170000000),
        "--fire": (FIRE, 150000000),
        "--resets": (RESETS, 136000000),
        "--passives": (MODS, 120000000),
        "--calling": ({"calling": CALLING["calling"]}, 110000000),
        "--tensile": ({"tensile": TENSILE["tensile"]}, 105000000),
        "--trueshot": ({"trueshot": TRUESHOT["trueshot"]}, 101000000),
        "--lock": ({"lock": LOCK["lock"]}, 97000000),
        "--extra": (EXTRA, 87000000),
        "--rapid": (RAPID, 80000000),
    }
    selected = [v for flag, v in groups.items() if flag in args]
    if len(selected) > 1:
        raise ValueError("Choose one control group")
    return selected[0] if selected else (SENTINEL, 74000000)


def profile(build):
    if build is None:
        return [
            "tests/marks.simc",
            "actions=auto_shot",
            "actions+=/arcane_shot",
            "actions+=/steady_shot",
        ]
    if build not in BUILDS:
        raise ValueError(build)
    if build in OMNIUM:
        return profile("radiant_edge") + ["omnium_talents=" + RUNES]
    if build in CHAKRAM:
        extra = "/moonlight_chakram:1" + (
            "/radiant_edge:1" if build == "radiant_edge" else ""
        )
        return [
            s + extra if s.startswith("hero_talents=") else s
            for s in profile("sanctified_armaments")
        ]
    if build in ARMAMENTS:
        return [
            s + "/sanctified_armaments:1" if s.startswith("hero_talents=") else s
            for s in profile("lunar_storm")
        ]
    if build in STORM:
        return [
            s + "/lunar_storm:1" if s.startswith("hero_talents=") else s
            for s in profile("moons_blessing")
        ]
    if build in MOON:
        return [
            s + "/moons_blessing:1" if s.startswith("hero_talents=") else s
            for s in profile("stargazer")
        ]
    if build in STARS:
        return [
            s + "/stargazer:1" if s.startswith("hero_talents=") else s
            for s in profile("hero_seven")
        ]
    if build in HERO:
        args = profile("mid2_class")
        choices = list(HERO)[:-1] if build == "hero_seven" else [build]
        args[args.index("hero_talents=sentinel:1")] += "".join(
            "/" + name + ":1" for name in choices
        )
        return args
    if build == "mid2_class":
        return profile("both_procs") + ["class_talents=" + MID2_CLASS]
    if build in FINISH:
        args = profile("tenacious")
        if build in BLEEDS:
            args[-2] += "/master_marksman:1"
        if build != "master":
            args[-2] += "/bullseye:1"
        return args
    if build in VOLUME:
        args = profile("pierce")
        args[-2] += f"/small_game_hunter:{1 if build=='small1' else 2}"
        if build not in ("small1", "small2"):
            args[-2] += "/accuracy_by_volume:1"
        if build in ("frenzy", "tenacious"):
            args[-2] += "/feathered_frenzy:1"
        if build == "tenacious":
            args[-2] += "/tenacious:1"
        return args
    if build in VISION:
        args = profile("salvo")
        args[-2] += "/unerring_vision:1"
        if build != "vision":
            args[-2] += "/bulletstorm:1"
        if build == "pierce":
            args[-2] += "/penetrating_shots:1"
        return args
    if build in VOLLEY:
        args = profile("quick")
        args[-2] += "/volley:1"
        if build == "salvo":
            args[-2] += "/salvo:1"
        return args
    if build in KILL:
        args = profile("unstable")
        args[-2] += "/kill_shot:1"
        if build == "quick":
            args[-2] += "/quick_draw:1"
        return args
    if build in EXPLOSIVE:
        args = profile("aim_mid")
        args[-2] += "/explosive_shot:1"
        if build != "explosive":
            args[-2] += "/precision_detonation:1"
        if build == "unstable":
            args[-2] += "/unstable_trigger:1"
        return args
    spec = "aimed_shot:1/precise_shots:1" + (
        "/critical_precision:1"
        if build not in ("precise", "aim_mid", "aim_base")
        else ""
    )
    if build in CHANNELS:
        spec += "/rapid_fire:1"
        if build == "take_aim" or build in (EXTRA | LOCK):
            spec += "/137058:1"
        if build in ("no_scope", "both", *LOCK):
            spec += "/no_scope:1"
        if build in ("unload", "both", *LOCK):
            spec += "/unload:1"
        if build in LOCK:
            spec += "/lock_and_load:1"
        if build in TRUESHOT:
            spec += "/trueshot:1"
        if build in TENSILE:
            spec += "/tensile_bowstring:1"
        if build in AIM:
            if build in ("aim_mid", "aim_base"):
                spec += "/128380:1/137506:1"
                if build == "aim_mid":
                    spec += "/128710:1"
            else:
                spec += "/" + PASSIVES["passives"][0]
            spec += "/128717:1/focus_fire:1/137057:" + (
                "1" if build == "aim2a" else "2"
            )
            if build not in ("aim2a", "aim2b"):
                spec += "/137056:1"
        if build in CALLING:
            spec += "/calling_the_shots:1"
        if build in RESETS or build in FIRE or build in QUIVER:
            spec += "/" + PASSIVES["passives"][0]
            if build not in ("surging", "fire"):
                spec += "/128716:1"
            if build != "focused":
                spec += "/128717:1"
        if build in QUIVER:
            spec += "/windrunner_quiver:1"
        if build in FIRE or build == "quiver_fire":
            spec += "/focus_fire:1"
        if build in PASSIVES:
            spec += "/" + PASSIVES[build][0]
    return [
        s
        for s in Path("tests/marks.simc").read_text().splitlines()
        if not s.startswith("actions")
    ] + ["spec_talents=" + spec, "hero_talents=sentinel:1"]


def sample(sim, level, ratings, seed, n=N, *, build=None, iterations=False):
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "fight.json"
        subprocess.run(
            [
                sim,
                *profile(build),
                f"main_hand=rangercaptains_lethal_recurve,id=249288,ilevel={level}",
                *[
                    f"gear_{s}_rating={v}"
                    for s, v in zip(
                        ("crit", "haste", "mastery", "versatility"),
                        ratings,
                        strict=True,
                    )
                ],
                "max_time=120",
                f"iterations={n+1}",
                f"seed={seed}",
                *(
                    ["deterministic=1", "report_iteration_data=50"]
                    if iterations
                    else []
                ),
                f"json2={report}",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        doc = json.loads(report.read_text())
    p = doc["sim"]["players"][0]
    gear = p["gear"]["main_hand"]
    bow = gear["gildra_weapon"]
    d = p["collected_data"]["dps"]
    if (
        doc["git_revision"] != "18428cd"
        or d["count"] != n
        or (not iterations and doc["sim"]["options"]["seed"] != seed)
        or bow["speedSeconds"] != 3
        or not gear["gildra_no_item_effects"]
    ):
        raise ValueError(level)
    shots = {
        s["name"]: s["num_direct_results"]["mean"]
        for s in p["stats"]
        if "num_direct_results" in s
    }
    expected = {"auto_shot", "arcane_shot", "steady_shot"}
    if build:
        if p["talents"] != BUILDS[build]:
            raise ValueError("Unexpected talents")
        expected.add("aimed_shot")
    if build in CHANNELS:
        expected.add("rapid_fire")
        ticks = {
            s["name"]: s["num_tick_results"]["mean"]
            for s in p["stats"]
            if "num_tick_results" in s
        }
        expected_ticks = {"rapid_fire"}
        if build in WITH_EXPLOSIVE:
            expected.add("explosive_shot")
            expected_ticks.add("explosive_shot")
        if build in BLEEDS:
            expected.add("master_marksman")
            expected_ticks.add("master_marksman")
            bleed = next(
                s["portion_aps"]["mean"]
                for s in p["stats"]
                if s["name"] == "master_marksman"
            )
        if build in WITH_ARMAMENTS:
            expected.add("sanctified_armaments")
            expected_ticks.add("sanctified_armaments")
        if set(ticks) != expected_ticks:
            raise ValueError(ticks)
        shots.update(ticks)
    if build in ("unload", "both", *LOCK):
        expected.add("arcane_shot_unload")
    if build in WITH_VOLLEY:
        expected.add("volley")
    if build in EXECUTE:
        for name in ("kill_shot", "kill_shot_unload"):
            expected.add(name)
            shots.setdefault(name, 0)
    if build in WITH_STORM:
        expected.add("lunar_storm")
    if build in OMNIUM:
        expected.add("rune_of_unleashed_fire")
        (fire,) = [s for s in p["stats"] if s["id"] == 1286970]
        if not any(c["id"] == 1287663 for c in fire["children"]):
            raise ValueError("Missing Lingering")
    if build in WITH_CHAKRAM:
        (child,) = [
            c
            for s in p["stats"]
            if s["name"] == "moonlight_chakram"
            for c in s["children"]
            if c["id"] == 1266081
        ]
        shots["moonlight_chakram_damage"] = child["num_direct_results"]["mean"]
        expected.add("moonlight_chakram_damage")
    if set(shots) != expected:
        raise ValueError(shots)
    row = (
        level,
        gear["agility"],
        int(bow["minDamage"] + bow["maxDamage"]),
        *ratings,
        seed,
        n,
        shots["auto_shot"],
        shots["arcane_shot"],
        shots["steady_shot"],
        *([shots["aimed_shot"]] if build else []),
        *([shots["rapid_fire"]] if build in CHANNELS else []),
        *([shots.get("arcane_shot_unload", 0)] if build in (EXTRA | LOCK) else []),
        *([shots["explosive_shot"]] if build in WITH_EXPLOSIVE else []),
        *([shots["kill_shot"], shots["kill_shot_unload"]] if build in EXECUTE else []),
        *([shots["volley"]] if build in WITH_VOLLEY else []),
        *(
            [shots.get("master_marksman", 0), bleed if build in BLEEDS else 0]
            if build in FINISH
            else []
        ),
        *([shots["lunar_storm"]] if build in WITH_STORM else []),
        *([shots["sanctified_armaments"]] if build in WITH_ARMAMENTS else []),
        *([shots["moonlight_chakram_damage"]] if build in WITH_CHAKRAM else []),
        d["mean"],
        d["mean_std_dev"],
    )

    if not iterations:
        return row
    if not doc["sim"]["options"]["deterministic"] or n % 2:
        raise ValueError("Expected complete deterministic halves")
    halves = doc["sim"]["iteration_data"]
    if any(len(halves[side]) != n // 2 for side in ("low", "high")):
        raise ValueError("Truncated iteration report")
    return row, {
        x["seed"]: x["metric"] for side in ("low", "high") for x in halves[side]
    }


if __name__ == "__main__":
    w = csv.writer(sys.stdout, lineterminator="\n")
    w.writerow(
        "ilevel agility weapon_sum crit haste mastery versatility seed n auto arcane steady dps se".split()
    )
    for i, level in enumerate((269, 287)):
        for j, r in enumerate(RATINGS):
            w.writerow(sample(sys.argv[1], level, r, 71000000 + i * 100 + j))
