"""Recheck archived cross-edition evidence, keeping historical and current measurements separate."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

import gear_acceptance
import gear_area_audit
import gear_dalrend_audit
import gear_expertise_audit
import gear_highland_audit
import gear_ironweave_audit
import gear_stoneflower_audit
import gear_dire_offhand_audit
import gear_trueaim_audit
import gear_stationary_audit
import gear_mainhand_audit
import gear_terrace_audit
import gear_reactive_audit
import gear_wind_audit
import gear_defensive_audit
import gear_swine_audit
import gear_trigger_audit
import gear_shot_audit
import gear_hybrid_audit
import gear_shield_audit
import gear_pair_audit
import gear_relic_audit
import gear_dispel_audit
import gear_rod_audit
import gear_axe_audit
import gear_trinket_audit
import gear_survival_audit
import gear_active_audit
import gear_lash_audit
import gear_force_audit
import gear_crowd_audit
import gear_hide_audit
import gear_batch_release_audit
import gear_eye_audit
import gear_guardian_audit
import gear_justice_audit
import gear_loksey_audit
import gear_passive_audit
import gear_partial_effect_audit
import gear_opposite_audit
import gear_piercing_audit
import gear_regen_audit
import gear_silksand_audit
import gear_skill_audit
import gear_tank_load
import gear_tank_mixed
import gear_tank_queue
import gear_tank_roster
import gear_utility_audit
import gear_utility_extra
from verify_tank_alternatives import require

RELEASES = (
    ("area-sets-dev", gear_area_audit.audit),
    ("regen-dev", gear_regen_audit.audit),
    ("forever-ranged-dev", gear_passive_audit.audit),
    ("forever-piercing-dev", gear_piercing_audit.audit),
    ("forever-highland-dev", gear_highland_audit.audit),
    ("forever-utility-dev", gear_utility_audit.audit),
    ("forever-utility-extra-dev", gear_utility_extra.audit),
    ("forever-justice-dev", gear_justice_audit.audit),
    ("forever-silksand-dev", gear_silksand_audit.audit),
    ("forever-dalrend-dev", gear_dalrend_audit.audit),
    ("forever-loksey-dev", gear_loksey_audit.audit),
    ("forever-skills-dev", gear_skill_audit.audit),
    ("forever-expertise-dev", gear_expertise_audit.audit),
    ("forever-ironweave-dev", gear_ironweave_audit.audit),
    ("forever-stoneflower-dev", gear_stoneflower_audit.audit),
    ("forever-dire-offhand-dev", gear_dire_offhand_audit.audit),
    ("forever-trueaim-dev", gear_trueaim_audit.audit),
    ("forever-stationary-dev", gear_stationary_audit.audit),
    ("forever-mainhand-dev", gear_mainhand_audit.audit),
    ("forever-reactive-dev", gear_reactive_audit.audit),
    ("forever-wind-dev", gear_wind_audit.audit),
    ("forever-defensive-dev", gear_defensive_audit.audit),
    ("forever-swine-dev", gear_swine_audit.audit),
    ("forever-trigger-dev", gear_trigger_audit.audit),
    ("forever-shots-dev", gear_shot_audit.audit),
    ("forever-hybrid-dev", gear_hybrid_audit.audit),
    ("forever-shields-dev", gear_shield_audit.audit),
    ("forever-relics-dev", gear_relic_audit.audit),
    ("forever-dispels-dev", gear_dispel_audit.audit),
    ("forever-rod-dev", gear_rod_audit.audit),
    ("forever-axes-dev", gear_axe_audit.audit),
    ("forever-trinkets-dev", gear_trinket_audit.audit),
    ("forever-survival-dev", gear_survival_audit.audit),
    ("forever-active-dev", gear_active_audit.audit),
    ("forever-lash-dev", gear_lash_audit.audit),
    ("forever-force-dev", gear_force_audit.audit),
    ("forever-crowd-dev", gear_crowd_audit.audit),
    ("forever-defense-pools-dev", gear_hide_audit.audit),
    ("forever-batch-release-dev", gear_batch_release_audit.audit),
    ("forever-eye-dev", gear_eye_audit.audit),
    ("forever-guardian-dev", gear_guardian_audit.audit),
)


def coverage(folder):
    with (folder/"forever-coverage.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.reader(stream, delimiter=";"))[1:]
    require(len(rows) == len({row[0] for row in rows}) == 928, "Incomplete loot catalog")
    return {row[0]: (row[1:3], int(row[3])) for row in rows}


def chain(root):
    previous = root/"holy-dev"
    table = coverage(previous)
    steps = []
    for name, check in RELEASES:
        folder = root/name
        check(folder)
        if name != "area-sets-dev":
            for key in ("forever-coverage.csv", "remaining.csv"):
                require((folder/("previous-"+key)).read_bytes() == (previous/key).read_bytes(),
                        "Discontinuity in Forever coverage")
        if name=="forever-reactive-dev":
            for ident,routes in gear_reactive_audit.additions(folder).items():
                label,count = table[str(ident)]
                table[str(ident)] = ([label[0],label[1]+" | "+" | ".join(routes)],count)
        current = coverage(folder)
        require(current.keys() == table.keys() and all(current[i][0] == table[i][0] and
                current[i][1] >= table[i][1] for i in table), "Lost or renamed loot")
        steps.append(dict(release=name, items=sum(n > 0 for _, n in current.values()),
                          placements=sum(n for _, n in current.values()),
                          sha256=hashlib.sha256((folder/"forever-coverage.csv").read_bytes()).hexdigest()))
        previous, table = folder, current
    return steps


def healer_routes(root, historical):
    folder = root/"retail-healer-conditions-dev"
    matrix = json.loads((folder/"matrix-check.json").read_bytes())
    proof = json.loads((folder/"healer-routes.json").read_bytes())
    require(proof.get("version")==2 and matrix["checks"]==historical["checks"],
            "Unexpected healer matrix or legacy evidence")
    paths = {"healer-swaps", "healer-routes", "conditions", "echo"}
    require(set(matrix["sha256"])==paths and
            matrix["sha256"]["healer-swaps"]==historical["sha256"]["healer-swaps"],
            "Different healer source comparisons")
    # The small archive contains only this section of the matrix. The rest
    # was independently checked against the historical evidence above.
    current = gear_acceptance.evaluate(folder)
    require(current["checks"]["healerRoutes"]=="pass" and
            all(current["sha256"][name]==matrix["sha256"][name] for name in paths),
            "Healer route replay or inputs changed")
    return dict(counts=proof["counts"], sha256=matrix["sha256"])


def evaluate(root):
    historical = gear_acceptance.evaluate(root/"holy-dev")
    require(historical == json.loads((root/"holy-dev/gear-gates.json").read_bytes()),
            "Historical gate results or evidence changed")
    healing = healer_routes(root, historical)
    forever = chain(root)
    mixed = root/"retail-mixed-dev"
    pair = gear_tank_mixed.audit(mixed, "dev")
    require(pair == gear_tank_mixed.audit(mixed, "isolated"), "Different isolated choices")
    latest = root/"retail-tank-roster-dev"
    roster = [gear_tank_roster.audit(latest, s) for s in gear_tank_roster.SPECS]
    load = [gear_tank_load.audit(latest, spec) for spec in (268, 581)]
    smoke = json.loads((latest/"smoke-final.json").read_bytes())
    require(smoke["origin"] == "https://dev.wowarcana.com" and smoke["webImage"] == "wowarcana-dev-web:3deb9e7d0"
            and smoke["simulationImage"] == "wowarcana-dev-sim:0d4d04f93" and
            smoke["foreverWorker"] == gear_utility_audit.NEW and all(smoke[k] == "healthy" for k in
            ("web", "api", "simulation", "edge", "postgres", "forever-market")), "Wrong DEV release")
    require(smoke["status"] == json.loads((mixed/"smoke-final.json").read_bytes())["status"]
            and smoke["guestSaved"] == 0 and smoke["unverifiedRaidRequest"] in (400, 422), "DEV smoke changed")
    queued = root/"retail-tank-queue-dev"
    queue = {"four": gear_tank_queue.audit(gear_tank_queue.read(queued/"four.json"), "four", latest)}
    if (queued/"pair.json").is_file():
        queue["pair"] = gear_tank_queue.audit(gear_tank_queue.read(queued/"pair.json"), "pair", latest)
    admission = root/"retail-tank-admission-dev"
    reserved = {group: gear_tank_queue.audit(gear_tank_queue.read(admission/(group+".json")),
                                            group, latest, admission=True)
                for group in ("pair", "four")}
    controls = root/"forever-dalrend-dev"/"ui"
    for path in controls.iterdir():
        require(path.read_bytes() == (admission/"dalrend-web"/path.name).read_bytes(),
                "Changed Dal Rend UI after the web release")
    previous_four = gear_tank_queue.read(queued/"four.json")["rows"]
    current_four = gear_tank_queue.read(admission/"four.json")["rows"]
    for old, new, result in zip(previous_four, current_four, reserved["four"], strict=True):
        # The previous capture did not record encounter or token ids. Compare
        # every other field, including duplicate drops and rejected candidates.
        comparable = [{k: v for k, v in t.items() if k not in ("encounter", "token")} for t in new["targets"]]
        require(old["targets"] == comparable, "Changed all-slot results after admission control")
        result["previousMatches"] = len(comparable)
    worker = gear_tank_queue.read(root/"forever-dalrend-dev"/"smoke-final.json")
    before = gear_tank_queue.read(admission/"smoke-before.json")
    current = gear_tank_queue.read(admission/"smoke-final.json")
    for snapshot, image in ((before, worker["webImage"]), (current, "wowarcana-dev-web:1649518e8")):
        require(snapshot["webImage"] == image and snapshot["origin"] == smoke["origin"]
                and snapshot["foreverWorker"] == worker["foreverWorker"] == gear_dalrend_audit.NEW
                and snapshot["simulationImage"] == worker["simulationImage"]
                and snapshot["status"] == worker["status"] and snapshot["guestSaved"] == 0
                and snapshot["unverifiedRaidRequest"] == 400 and snapshot["locations"] == 31
                and all(snapshot[k] == "healthy" for k in ("web","api","simulation","edge","postgres","forever-market")),
                "Incorrect tank admission release")
    require(current["status"]==smoke["status"] and current["simulationImage"]==smoke["simulationImage"]
            and current["locations"]==31, "DEV endpoint regression")
    previous_worker = gear_tank_queue.read(root/"forever-trueaim-dev"/"smoke-final.json")
    for key in ("origin", "webImage", "simulationImage", "status", "locations", "guestSaved", "unverifiedRaidRequest"):
        require(previous_worker[key] == current[key], f"Changed DEV setting or response: {key}")
    latest_web = gear_partial_effect_audit.audit(root/"forever-partial-effect-dev", previous_worker)
    for phase in ("before","after","final"):
        latest_worker = gear_tank_queue.read(root/"forever-stationary-dev"/("smoke-"+phase+".json"))
        expected = latest_web if phase=="before" else latest_web | {"foreverWorker":gear_stationary_audit.NEW}
        require(latest_worker==expected | {"checkedAt":latest_worker["checkedAt"]},"Stationary DEV regression")
    opposite = root/"forever-opposite-dev"
    require((opposite/"before/forever-stationary-dev.json").read_bytes()==
            (root/"forever-stationary-dev/ui/forever-stationary-dev.json").read_bytes(),"Different prior UI")
    latest_web = gear_opposite_audit.audit(opposite,latest_worker)
    for phase in ("before","after","final"):
        latest_worker = gear_tank_queue.read(root/"forever-mainhand-dev"/("smoke-"+phase+".json"))
        expected = latest_web if phase=="before" else latest_web | {"foreverWorker":gear_mainhand_audit.NEW}
        require(latest_worker==expected | {"checkedAt":latest_worker["checkedAt"]},"Main hand DEV regression")
    terrace = root/"forever-december-review-dev"
    control = gear_tank_queue.read(root/"holy-dev/forever-set-dev.json")[0]
    routes = gear_terrace_audit.audit(terrace,latest_worker,control)
    routes.update(gear_terrace_audit.class_controls(terrace))
    latest_worker = gear_tank_queue.read(terrace/"smoke-final.json")
    for folder,worker in (("forever-reactive-dev",gear_reactive_audit.NEW),
                          ("forever-wind-dev",gear_wind_audit.NEW),
                          ("forever-defensive-dev",gear_defensive_audit.NEW),
                          ("forever-swine-dev",gear_swine_audit.NEW),
                          ("forever-trigger-dev",gear_trigger_audit.NEW),
                          ("forever-shots-dev",gear_shot_audit.NEW),
                          ("forever-hybrid-dev",gear_hybrid_audit.NEW),
                          ("forever-shields-dev",gear_shield_audit.NEW)):
        for phase in ("before","after","final"):
            snap = gear_tank_queue.read(root/folder/("smoke-"+phase+".json"))
            expected = latest_worker if phase=="before" else latest_worker | dict(
                webImage="wowarcana-dev-web:3feca41ff",foreverWorker=worker)
            require(snap==expected | {"checkedAt":snap["checkedAt"]},f"{folder} DEV regression")
            latest_worker = snap
    latest_worker = gear_pair_audit.audit(root/"forever-pair-dev",latest_worker)
    releases = (
        ("forever-relics-dev",gear_relic_audit.NEW),
        ("forever-dispels-dev",gear_dispel_audit.NEW),
        ("forever-rod-dev",gear_rod_audit.NEW),
        ("forever-axes-dev",gear_axe_audit.NEW),
        ("forever-trinkets-dev",gear_trinket_audit.NEW),
        ("forever-survival-dev",gear_survival_audit.NEW),
        ("forever-active-dev",gear_active_audit.NEW),
        ("forever-lash-dev",gear_lash_audit.NEW),
        ("forever-force-dev",gear_force_audit.NEW),
        ("forever-crowd-dev",gear_crowd_audit.NEW),
        ("forever-defense-pools-dev",gear_hide_audit.NEW),
        ("forever-batch-release-dev",gear_batch_release_audit.NEW),
        ("forever-eye-dev",gear_eye_audit.NEW),
        ("forever-guardian-dev",gear_guardian_audit.NEW),
    )
    for folder,worker in releases:
        changes = dict(foreverWorker=worker)
        if folder=="forever-trinkets-dev":
            changes["webImage"] = gear_trinket_audit.WEB
        if folder=="forever-batch-release-dev":
            changes["webImage"] = gear_batch_release_audit.WEB
        if folder=="forever-eye-dev":
            changes["webImage"] = gear_eye_audit.WEB
        if folder=="forever-guardian-dev":
            changes["webImage"] = gear_guardian_audit.WEB
        for phase in ("before","after","final"):
            snap = gear_tank_queue.read(root/folder/("smoke-"+phase+".json"))
            expected = latest_worker if phase=="before" else latest_worker | changes
            require(snap==expected | {"checkedAt":snap["checkedAt"]},f"{folder} DEV regression")
            latest_worker = snap
    return dict(historicalChecks=historical["checks"], terrace=routes, forever=forever, mixed=pair, roster=roster, load=load,
                healerRoutes=healing, queue=queue, reserved=reserved, latestSmoke=latest_worker,
                smoke=smoke, scope="Archived measurements at their respective releases. Not a full fresh sweep or an in-game validation.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    result = evaluate(parser.parse_args().root)
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if set(result["historicalChecks"].values()) == {"pass"} else 1)
