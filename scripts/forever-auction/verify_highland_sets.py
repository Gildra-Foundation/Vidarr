"""Cross-check Highlander thresholds against real WoWSims equipment changes."""
import argparse
from copy import deepcopy
from itertools import product
import json
from pathlib import Path
from statistics import mean

from calibrate import digest
from market_jobs import import_request
from native_loot import NATIVE_SLOTS, validate_set_change
from native_sets import RULES
from player_gear import PlayerGear
from reference_calibrate import Reference, perturb
from set_effects import simulate
from variants import MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls


def verify(database, bundle, reference, report):
    catalog = MarketCatalog.load(database)
    profiles = dict(controls(bundle, catalog))
    records = []
    with Reference(reference/"score") as engine:
        for spec, key, old in (("paladin-retribution", 468, 20058), ("warrior-fury", 467, 20057)):
            kind, _, native, player = profiles[spec]
            require(native["shoulders"] == old and catalog.items[old]["setId"] == key, "Different preset")
            slots = NATIVE_SLOTS[:16] + ["relic" if kind == "paladin" else "ranged"]
            for belt, feet in product((False, True), repeat=2):
                gear = native | {"waist": old-16 if belt else native["waist"],
                                 "feet": old-9 if feet else native["feet"]}
                count = 1 + belt + feet
                before = import_request(deepcopy(player.request))
                before["simOptions"] = dict(iterations=750, randomSeed="3241701", useLabeledRands=True)
                before["raid"]["parties"][0]["players"][0]["equipment"]["items"] = [
                    {"id": gear[k]} if gear.get(k) else {} for k in slots]
                after = deepcopy(before)
                after["raid"]["parties"][0]["players"][0]["equipment"]["items"][2] = {"id":9476}
                a, b = [PlayerGear(q, catalog) for q in (before, after)]
                require(all(x.valid(x.original) for x in (a, b)), "Invalid control")
                out = simulate(reference, before, a.original, b.original)
                expected = [dict(id=key, count=count, name=RULES[str(key)]["name"])] if count > 1 else []
                require(out["gained"] == {"bonuses":[]} and out["lost"]["bonuses"] == expected,
                        "Unexpected threshold")
                try:
                    validate_set_change(catalog, gear, {"shoulders":9476})
                except ValueError as exc:
                    require(count > 1 and str(exc) == "Set bonus cannot be excluded", "Unexpected refusal")
                else:
                    require(count == 1, "Native comparison would ignore a set bonus")
                baseline = engine.score(before)
                disabled = out["lost"].get("scores", baseline)
                require(len(disabled) == 750, "Missing control scores")
                # Spells 7503 and 7597 grant 5 stamina and one percentage point of crit.
                if count > 1:
                    if count == 2:
                        trial = perturb(before, 2, -5)
                    else:
                        # Only physical crit changes. Rating would also alter spell crit.
                        trial = deepcopy(before)
                        stats = trial["raid"]["parties"][0]["players"][0].setdefault("bonusStats", {})
                        stats.setdefault("stats", [0]*39)
                        pseudo = stats.setdefault("pseudoStats", [])
                        pseudo.extend([0]*(32-len(pseudo)))
                        pseudo[14] -= 1
                        # WoWSims subtracts the melee share from the ranged total.
                        pseudo[25] -= 1
                    independent = engine.score(trial)
                    require(independent == disabled, f"Different control for {spec} at {count} pieces")
                records.append(dict(spec=spec, belt=belt, feet=feet, lost=expected, nativeAllowed=count == 1,
                                    dps=mean(baseline), disabledDps=mean(disabled), baseline=digest(baseline),
                                    control=digest(out)))
                print(spec, belt, feet, count, mean(baseline)-mean(disabled), flush=True)
    report.write_text(json.dumps(records, indent=2)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database", "bundle", "reference", "report"):
        parser.add_argument("--"+key, type=Path, required=True)
    verify(**vars(parser.parse_args()))
