"""Recheck archived cross-edition evidence, keeping historical and current measurements separate."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

import gear_acceptance
import gear_area_audit
import gear_highland_audit
import gear_passive_audit
import gear_piercing_audit
import gear_regen_audit
import gear_tank_load
import gear_tank_mixed
import gear_tank_roster
import gear_utility_audit
from verify_tank_alternatives import require

RELEASES = (
    ("area-sets-dev", gear_area_audit.audit),
    ("regen-dev", gear_regen_audit.audit),
    ("forever-ranged-dev", gear_passive_audit.audit),
    ("forever-piercing-dev", gear_piercing_audit.audit),
    ("forever-highland-dev", gear_highland_audit.audit),
    ("forever-utility-dev", gear_utility_audit.audit),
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
        current = coverage(folder)
        require(current.keys() == table.keys() and all(current[i][0] == table[i][0] and
                current[i][1] >= table[i][1] for i in table), "Lost or renamed loot")
        steps.append(dict(release=name, items=sum(n > 0 for _, n in current.values()),
                          placements=sum(n for _, n in current.values()),
                          sha256=hashlib.sha256((folder/"forever-coverage.csv").read_bytes()).hexdigest()))
        previous, table = folder, current
    return steps


def evaluate(root):
    historical = gear_acceptance.evaluate(root/"holy-dev")
    require(historical == json.loads((root/"holy-dev/gear-gates.json").read_bytes()),
            "Historical gate results or evidence changed")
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
    return dict(historicalChecks=historical["checks"], forever=forever, mixed=pair, roster=roster, load=load,
                smoke=smoke, scope="Archived measurements at their respective releases. Not a full fresh sweep or an in-game validation.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    result = evaluate(parser.parse_args().root)
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if set(result["historicalChecks"].values()) == {"pass"} else 1)
