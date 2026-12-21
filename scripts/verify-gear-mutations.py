"""Verify rejection of corrupted copies of the saved DEV evidence."""

import argparse
import json
from copy import deepcopy
from pathlib import Path

import gear_effect_audit as effects
import gear_hand_audit as h
import gear_inventory_audit as inventory_audit
import gear_tank_alternatives as tank_alternatives
import gear_healing_audit as healing
import verify_holy_priest as holy
from gear_acceptance import creature_interactions, live_price_views, market_tooltips, mob_domain, mob_searches, raid_guard


def verify(d, holy_only=False):
    def read(k):
        return json.loads((d / (k + ".json")).read_bytes())

    def cases(name, check, inputs, mutations):
        if not check(*inputs):
            raise ValueError(f"{name} rejected original evidence")
        passed = []
        for desc, path, replace in mutations:
            values = deepcopy(inputs)
            node = values
            for x in path[:-1]:
                node = node[x]
            node[path[-1]] = replace
            if check(*values) is not False:
                raise ValueError(f"{name} accepted {desc} at {path}")
            passed.append(desc)
        return dict(group=name, passedOriginal=True, rejected=passed)

    rows = [
        cases(
            "holyTalents", holy.verified,
            [read("holy-"+k) for k in ("comparisons","grid","dbc")],
            [
                ("talent no longer selected", [0,"talents",0],596),
                ("positive direct estimate inflated", [0,"rows",0,"model","percent"],50),
                ("single-target loss recommended", [0,"rows",0,"eligible"],True),
                ("group loss masked", [0,"rows",2,"result"],"gain"),
                ("wrong healing spell", [0,"rows",0,"model","spell"],2050),
                ("different loadouts", [0,"rows",0,"model","trials",1,"swap","holyTalents"],[]),
                ("invented secondary healing", [0,"rows",0,"model","trials",0,"base","splash"],100),
                ("extra cooldown use", [0,"rows",0,"model","trials",0,"base","casts","2050"],12),
                ("missing workload", [1,0,"trial","casts"],{}),
                ("changed timing", [1,2,"stats","haste"],1.1),
                ("wrong game build", [2,"build"],"12.0.5"),
                ("wrong prayer cost", [2,"spells","596","mana"],1),
            ] + ([
                ("Echo loss recommended", [0,"rows",5,"eligible"],True),
                ("Echo party loss masked", [0,"rows",5,"decision","echo"],"gain"),
                ("wrong mastery change", [0,"rows",5,"change"],0),
                ("incorrect Echo rating", [0,"rows",5,"model","echo","rating"],0),
            ] if "mastery" in read("holy-comparisons") else []),
        ),
    ]
    if holy_only:
        print("PASS",len(rows[0]["rejected"]),"tampered priest inputs rejected")
        return
    engine = read("replay-final/wowsims")["engine"]
    native = read("replay-final/native-drops")
    worker = read("dev-smoke")["foreverWorker"]

    rows += [
        cases(
            "tankAlternatives", tank_alternatives.verified,
            [read("tank-direct-alternatives"), read("tank-alternatives")],
            [
                ("changed direct DTPS", [0,"rows",0,"trials",1,"dtps"], 0),
                ("changed ranking", [1,1,"rows",1,"percent"], 1),
                ("wrong slot", [1,0,"rows",1,"slot"], "WRIST"),
                ("unsafe swap recommended", [1,0,"rows",3,"eligible"], True),
                ("missing magic check", [1,0,"rows",1,"tank"], []),
                ("lost alternative", [1,1,"rows",1,"eligible"], False),
                ("wrong engine", [1,0,"rows",0,"tank",0,"engine"], "old"),
                ("concealed deaths", [1,1,"rows",1,"tank",1,"after","deaths"], 1),
                ("altered margin", [1,0,"rows",1,"comparisons",1,"margin"], 0),
                ("extra run", [1,1,"executions"], 9),
            ],
        ),
        cases(
            "handArmor", inventory_audit.measurements,
            [read("inventory-armor/"+k) for k in ("final/hand-armor","repeat/hand-armor","native-hand-armor")],
            [
                ("missing bonus contribution", [0, 'rows', 0, 'bonus'], 0),
                ("changed native armor delta", [1, 'rows', 0, 'nativeDelta'], 0),
                ("wrong placement slot", [2, 'placements', 0, 2], 'ranged'),
                ("altered shield fingerprint", [2, 'items', '6447'], '0'),
            ],
        ),
        cases(
            "inventorySearches", inventory_audit.inventory,
            inventory_audit.inputs(lambda name: read("inventory-armor/"+name), worker, d/"inventory-armor"),
            [
                ("inflated inventory count", [0, 0, 'inventoryCount'], 2),
                ("wrong DEV release", [1, 0, 'revision'], 'x'),
                ("changed native gain", [1, 0, 'native', 'gain'], 100),
                ("charged for owned item", [1, 0, 'bestDps', 'copper'], 1),
                ("unmeasured rogue conversion", [1, 2, 'native', 'unsupported'], False),
                ("altered offline estimate", [2, 0, 'gain'], 0),
                ("different live replay", [3, 3, 'native', 'gain'], 0),
                ("other guest can read search", [4, 'foreign'], 200),
                ("wrong search slot", [4, 'slots'], [1]),
                ("keyboard inaccessible", [5, 1, 'keyboard'], False),
                ("clipped view", [5, 3, 'overflow'], 1),
                ("wrong displayed item", [5, 0, 'item'], 0),
            ],
        ),
        cases(
            "itemEffects", effects.valid,
            [*(read("effect-searches/"+k) for k in ("before","after","replay","picker-effects")),read("dev-smoke"),d],
            [
                ("preexisting notice", [0,"shots",0,"scope"],"next"),
                ("wrong side", [1,"shots",0,"scope"],"old"),
                ("translation mismatch", [1,"shots",0,"text"],"new item DPS"),
                ("missed both", [1,"shots",8,"scope"],"next"),
                ("outside dungeon", [1,"shots",12,"scope"],None),
                ("unexpected notice", [1,"shots",16,"text"],"DPS"),
                ("missing saved text", [1,"shots",0,"labels"],[]),
                ("saved text language", [1,"shots",2,"labels"],["Эффект не проверен"]),
                ("missing saved marker", [1,"shots",19,"saved"],3),
                ("altered replay", [2,0,"trials",0,"dps"],0),
                ("different registry", [3,"unverified",0],0),
                ("different worker", [4,"foreverWorker"],"0"*40),
            ],
        ),
        cases(
            "healerTiming", healing.valid,
            [*(read("healer-"+k) for k in healing.FIELDS),read("retail-healer-dbc")],
            [
                ("changed workload", [0, 0, "spec"], 0),
                ("changed HPS", [1, 0, "measured", 0, "roleGain", "model", "trials", 1, "swap", "hps"], 0),
                ("replaced old item", [1, 0, "measured", 0, "currentItemId"], 0),
                ("edited haste", [2, 0, "stats", "spell_haste", "value"], 0),
                ("changed ability", [3, "65", 0, "id"], 0),
                ("changed boundary", [4, 0, "haste"], 0),
                ("missing casts", [5, 0, "trial", "casts"], {}),
                ("changed debt", [5, 7, "trial", "deficit"], 999),
                ("edited reference", [6, 0, "expected", "mana"], 999),
                ("missing spells", [7, "rows"], []),
            ],
        ),
        cases(
            "creatureControls",
            mob_domain,
            [
                read("forever-mob-reference"),
                read("forever-mob-native"),
                read("native-mobs"),
                engine,
                native["revision"],
                native["catalog"],
            ],
            [
                ("different sample count", [0, "iterations"], 749),
                ("seed", [1, "seed"], 1),
                ("unknown item digest", [2, "items", "6314"], "a" * 64),
                ("inactive bonus leaked", [0, "rows", 0, "disabled"], "b" * 64),
                ("false restoration", [0, "rows", 1, "different"], 0),
                ("edited probe", [1, "rows", 0, "probe"], "c" * 64),
                ("doubled attack power", [1, "rows", 1, "stats", "attackPower"], 20),
                ("different source", [1, "rows", 1, "routes"], []),
                ("wrong activation flag", [1, "rows", 1, "active"], False),
            ],
        ),
        cases(
            "creatureSearches",
            mob_searches,
            [
                read("forever-mob-before"),
                read("forever-mob-dev"),
                read("forever-mob-replay"),
                worker,
                engine,
                native["revision"],
            ],
            [
                ("changed baseline", [0, 0, "baselineDps"], 0),
                ("changed result", [1, 0, "bestDps", "gain"], 0),
                ("old worker", [1, 0, "revision"], "previous"),
                ("wrong target", [1, 0, "native", "targetType"], 3),
                ("inverted flag", [1, 1, "native", "bonusActive"], True),
                ("numeric historical refusal", [0, 1, "native", "unsupported"], 1),
                ("numeric replay refusal", [2, "rows", 2, "presetCheck", "unsupported"], 1),
                ("false hunter support", [1, 2, "native", "unsupported"], False),
                ("altered replay", [2, "rows", 3, "gain"], 1),
                ("wrong label", [1, 1, "rows", 0, "bonus"], "active"),
                ("missing mobile", [1, 3, "rows", 0, "width"], 1440),
                ("other guest sees job", [1, 5, "foreignGuestHTTP"], 200),
            ],
        ),
        cases(
            "raidRoster",
            raid_guard,
            [read("forever-raid-guard"), worker, engine, read("forever-set-dev")[0]],
            [
                ("wrong rejection", [0, "refusals", 1, "reason"], "Invalid profile"),
                ("rejected valid control", [0, "controls", 0, "source"], "combined"),
                ("phantom job", [0, "createdByRefusals"], 1),
                ("false raid drop", [0, "raids", 1, "count"], 1),
                (
                    "reordered case lost",
                    [0, "refusals", 2, "locations"],
                    ["scholomance", "barrow-deeps"],
                ),
            ],
        ),
    ]
    controls = read("native-hands")
    rows.extend([
        cases(
            "conditionalControls", h.conditional_controls,
            [read("conditional-slots"), read("native-creature-slots"),
             read("conditional-negative"), engine, native],
            [
                ("inflated domain", [0, "accepted", 0, 3], 12),
                ("changed refusal", [0, "refused", 0, 1], 0),
                ("wrong active target", [0, "primary", 0, "creature"], 0),
                ("edited primary samples", [0, "primary", 0, "restored"], "0" * 64),
                ("edited native samples", [0, "secondary", 0, "observed"], "f" * 64),
                ("unmeasured class", [1, "placements", 0, 0], "none"),
                ("wrong item digest", [1, "items", "273033"], "e" * 64),
                ("lost mutation", [2, 0, "case"], ""),
                ("wrong engine", [3], "0" * 40),
                ("wrong catalog", [4, "catalog"], "0" * 64),
            ],
        ),
        cases(
            "conditionalSearches", h.conditional_searches,
            [read("forever-creature-slots-before"), read("forever-creature-slots-dev"),
             read("forever-creature-slots-primary"), read("forever-creature-slots-replay"),
             worker, engine, native["revision"], controls, read("native-creature-slots"),
             read("forever-creature-slots-preview")],
            [
                ("wrong baseline release", [0, 0, "revision"], worker),
                ("different opponent", [1, 0, "creature"], "Undead"),
                ("wrong displayed bonus", [1, 0, "rows", 0, "bonus"], "inactive"),
                ("inactive target", [1, 1, "native", "bonusActive"], True),
                ("unexpected active estimate", [1, 2, "native"], {"unsupported": False}),
                ("wrong hand", [1, 6, "slots"], [15]),
                ("missing simulation", [2, "rows"], []),
                ("substituted primary gain", [3, "rows", 4, "gain"], 0),
                ("unmeasured conversion", [8, "placements", 0, 3], -1),
                ("different preview", [9, 0, "native", "gain"], 0),
            ],
        ),
        cases(
            "handControls", h.reviewed,
            [read("forever-hands"), controls, read("verified-loot"), native, False],
            [
                ("short audit", [0, "iterations"], 1),
                ("unverified placement", [0, "rows", 0, "slot"], "neck"),
                ("changed source", [0, "rows", 0, "routes", 0, 1], 0),
                ("wrong control", [1, "placements", 0, 3], "f" * 64),
                ("silent exclusion", [0, "excluded"], {}),
                ("unexpected approval", [0, "rejected"], {}),
                ("edited observation", [0, "rows", 45, "observed"], "f" * 64),
            ],
        ),
        cases(
            "handBaselines", h.baseline_proof, [read("forever-baselines"), controls],
            [
                ("short replay", [0, "iterations"], 1),
                ("synthetic primary", [0, "rows", 1, "effective", "main_hand", 1], "Ghost"),
                ("edited equipment", [0, "rows", 0, "gear", "main_hand"], 0),
                ("missing states", [0, "rows"], []),
                ("mismatched observations", [0, "rows", 0, "observed"], "a" * 64),
            ],
        ),
        cases(
            "handSearches", h.searches,
            [read("forever-hands-before"), read("forever-hands-dev"),
             read("forever-hands-primary"), read("forever-hands-replay"),
             worker, engine, native["revision"], controls],
            [
                ("foreign guest", [1, 0, "foreignGuestHTTP"], 200),
                ("wrong slot", [1, 0, "slots"], [16]),
                ("wrong profile", [1, 0, "rows", 0, "profileLabel"], "paladin-retribution"),
                ("missing language", [1, 1, "rows"], []),
                ("foreign item", [0, 2, "bestDps", "changes", 0, "item", "id"], 0),
                ("edited gain", [2, "rows", 0, "gain"], 0),
                ("fake confirmation", [3, "rows", 10, "presetCheck"], {"unsupported": False}),
                ("wrong revision", [4], h.PREVIOUS),
            ],
        ),
        cases(
            "hordeControls", h.reviewed,
            [read("forever-hands-orc"), read("native-horde"), read("verified-loot"), native, True],
            [
                ("unreviewed item", [0, "excluded", "9404"], "supported"),
                ("wrong race", [1, "controls", h.ORC, 1], "Human"),
                ("wrong source", [0, "rows", 2, "routes", 0, 1], 6907),
                ("different probe", [0, "rows", 1, "probe"], "0" * 64),
            ],
        ),
        cases(
            "hordeSearches", h.faction_replay,
            [read("forever-uldaman-before"), read("forever-uldaman-preview"), engine,
             native["revision"], read("forever-uldaman-dev"), read("forever-uldaman-replay"), worker],
            [
                ("wrong race", [0, 0, "race"], "RaceHuman"),
                ("wrong trial", [1, "rows", 0, "trials", 1, "id"], 9401),
                ("missing trial", [1, "rows", 3, "trials"], []),
                ("reused profile", [4, 2, "native", "preset"], "warrior-fury"),
                ("forged upgrade", [4, 3, "native"], {"gain": 10}),
                ("forged label", [4, 0, "rows", 0, "profileLabel"], "Воин, неистовство"),
                ("edited winner", [5, "rows", 0, "best", "gain"], 0),
            ],
        ),
        cases(
            "creatureInteractions", creature_interactions,
            [read("forever-creature-interactions"), engine, native["catalog"]],
            [
                ("changed race control", [0, "rows", 0, "neutral"], True),
                ("changed pet", [0, "rows", 2, "noPetOverride"], True),
                ("phantom gap", [0, "rows", 1, "different"], 1),
                ("restored score drift", [0, "rows", 5, "scores", "restored"], "0" * 64),
                ("changed mean", [0, "rows", 3, "dps", "active"], 1),
            ],
        ),
        cases(
            "sharedRingArtwork", market_tooltips,
            [read("forever-set-market-1819"), read("forever-market-tooltips-1819"), True],
            [
                ("other ring name", [1, "tooltips", 1, "expected"], "Welken Ring"),
                ("wrong artwork", [1, "tooltips", 1, "icon"], 999),
                ("duplicate slot", [1, "tooltips", 1, "index"], 0),
                ("clipped tooltip", [1, "tooltips", 1, "fits"], False),
                ("lost modifier", [1, "tooltips", 1, "item"], {"id": 11977}),
            ],
        ),
        cases(
            "livePaidChoices", live_price_views, [read("forever-set-market-1819")],
            [
                ("hidden paid option", [0, "rows", 0, "views", "comparison", "collapsed"], True),
                ("lower efficiency", [0, "bestValue", "gainPerGold"], 0),
                ("over budget", [0, "bestDps", "copper"], 10001),
            ],
        ),
    ])
    print("PASS", sum(len(r["rejected"]) for r in rows), "tampered inputs rejected")
    (d / "forever-mob-negative-checks.json").write_text(
        json.dumps(rows, indent=2) + "\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path)
    parser.add_argument("--holy-only", action="store_true")
    args = parser.parse_args()
    verify(args.reports, args.holy_only)
