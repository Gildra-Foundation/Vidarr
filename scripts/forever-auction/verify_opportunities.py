"""Count actual opportunities for the last fifteen effects, including alternative legal rotations."""
import argparse
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess

from calibrate import digest
from native_loot import NATIVE_SLOTS
from variants import MarketCatalog
from verify_dev_gear import require
from verify_effect_batch import choose
from verify_effect_components import sample
from verify_native_drops import controls
from verify_utility import primary

ALTERNATE = {9419:"warrior-fury", 10844:"hunter-marksmanship", 18082:"hunter-marksmanship",
             18396:"warrior-fury", 273003:"warrior-fury"}
ITEMS = (3456,5198,9419,9492,10844,11808,13353,13382,18082,18354,18396,273003,273041,273840,276743)


def score(binary, q):
    proc = subprocess.run([binary], input=json.dumps(q)+"\n", text=True, capture_output=True,
                          check=True, timeout=180)
    scores = json.loads(proc.stdout)["scores"]
    require(len(scores) == 750 and min(scores) > 0, "Invalid scores")
    return digest(scores), json.loads(proc.stderr) if proc.stderr else None


def measure(database, bundle, reference, probe, folder, output, stage):
    catalog = MarketCatalog.load(database)
    profiles = dict(controls(bundle, catalog))
    output.mkdir(exist_ok=True, parents=True)
    if stage == "native":
        os.environ["FOREVER_COUNT_ACTIONS"] = "1"
    for i, alt in [(i, True) for i in ALTERNATE] + [(i, False) for i in ITEMS]:
        path = output / (str(i) + ("-alternate" if alt else "") + ".json")
        ref = json.loads((folder/"ref"/f"{i}.json").read_bytes())
        if stage == "primary":
            if alt:
                spec, index = ALTERNATE[i], 14
                q = primary(profiles[spec][3], index, i)
                q["simOptions"]["iterations"] = 750
            else:
                spec, index, q = choose(i, catalog, profiles)
                require(digest(q) == ref["request"], "Different reference")
            trace, metrics = score(reference/"score-opportunities", q)
            if alt:
                full, _ = score(reference/"score-pair", q)
                clone = deepcopy(q)
                clone["raid"]["parties"][0]["players"][0]["equipment"]["items"][index]["id"] += 82000000
                stripped, _ = score(reference/"score-pair-effect", clone)
            else:
                full, stripped = ref["primary"], ref["stripped"]
            require(trace == full and metrics["complete"] >= metrics["harmful"] >= 0 and metrics["taken"] >= 0,
                    "Counter changed rotation")
            result = dict(id=i, spec=spec, slot=NATIVE_SLOTS[index], index=index, item=ref["item"],
                          request=digest(q), primary=full, stripped=stripped, events=metrics)
            print(path.stem, spec, metrics, full == stripped, flush=True)
        else:
            result = json.loads(path.read_bytes())
            require(result["id"] == i and result["item"] == ref["item"], "Different item")
            result["native"] = sample(catalog, profiles, result, bundle, probe, actions=True)
            if not alt:
                baseline = json.loads((folder/"native"/f"{i}.json").read_bytes())
                require(result["native"] == baseline | {"actions":result["native"]["actions"]}, "Different native data")
            print(path.stem, list(result["native"]["actions"]), flush=True)
        path.write_text(json.dumps(result, indent=2)+"\n")


def audit(output):
    """Reject alternate rotations that could actually roll one of these effects."""
    expected = {str(i) for i in ITEMS} | {f"{i}-alternate" for i in ALTERNATE}
    require({p.stem for p in output.glob("*.json")} == expected, "Incomplete trigger samples")
    warrior = {"Bloodrage","Bloodthirst","Death Wish","Deep Wounds","Execute","Hamstring","Heroic Strike",
               "Melee (Extra Attack)","Melee (Main-Hand)","Melee (Off-Hand)","Rage gains","Reckless Swings",
               "Rend","Whirlwind"}
    hunter = {"Aimed Shot","Arcane Shot","Auto Shot","Multi-Shot","Rapid Fire","Serpent Sting",
              "Item - Burst of Knowledge","Item - Second Wind","Pet - Bite","Pet - Claw","Pet Melee"}
    data = {k: json.loads((output/(k+".json")).read_bytes()) for k in expected}
    for key, r in data.items():
        n = r["native"]
        require(str(r["id"]) == key.split("-")[0] and r["primary"] == r["stripped"] and
                n["observed"] == n["restored"] == n["after"] and n["actions"] and
                n["starts"] == 750 and all(n[k] == r[k] for k in ("id","spec","item","slot")),
                "Different rotation or item")
    for i, spec in ALTERNATE.items():
        base, alt = data[str(i)], data[f"{i}-alternate"]
        n = alt["native"]
        require(alt["spec"] == spec and base["item"] == alt["item"] and
                base["events"]["harmful"] > 0 and alt["events"]["complete"] > 0 and
                alt["events"]["harmful"] == 0, "Invalid harmful-spell control")
        ranged = spec == "hunter-marksmanship"
        require(set(n["actions"]) == (hunter if ranged else warrior) and
                (n["attempts"] == 0) == ranged and (n["weak"] == n["after"]) == ranged,
                "Unexpected attack rotation")
    belt = data["273041"]
    require(belt["spec"] == "rogue-combat" and belt["events"]["taken"] == 0 and
            data["9419"]["events"]["taken"] > 0 and belt["native"]["attempts"] > 0,
            "Incoming hit control failed")
    require(data["13353"]["events"]["pets"] == [0] and max(data["18354"]["events"]["pets"]) > 0,
            "Guardian control changed")
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database", "bundle", "reference", "probe", "folder", "output"):
        parser.add_argument("--"+key, type=Path, required=True)
    parser.add_argument("stage", choices=("primary","native"))
    measure(**vars(parser.parse_args()))
    if args.stage == "native":
        audit(args.output)
