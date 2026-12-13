"""Cross-check the two public DEV neck trials without equating different baselines."""
import argparse
import json
import statistics
from itertools import product
from pathlib import Path

from auctions import equipment, with_gear, EquipLimits
from calibrate import preset, Scorer, paired
from inventory import FOREVERSIMS
from native_loot import combat_data, validate_set_change
from variants import MarketCatalog
from verify_dev_gear import require

ITEMS = {"dire-maul": 18397, "scholomance": 13960}


def verify(database, bundle, browser):
    rows = json.loads(browser.read_bytes())
    expected = set(product(("en", "ru"), (390, 1440), ITEMS))
    samples = {}
    for r in rows:
        place = r["place"]
        expected.remove((r["lang"], r["width"], place))
        ident = ITEMS[place]
        winner, native = r["winner"], r["native"]
        change, = winner["changes"]
        require(r["state"] == "done" and r["icons"] == 2 and winner["copper"] == 0 and
                change["slot"] == "Neck" and change["oldItem"] == {"id": 6723} and
                change["item"] == {"id": ident} and any(s["location"] == place for s in change["sources"]),
                "Unexpected source, slot or replacement")
        require(abs(winner["dps"] - r["baseline"] - winner["gain"]) < 1e-8 and
                winner["gain"] > 1.96 * winner["gainStandardError"] >= 0, "Inconsistent primary comparison")
        require(native["preset"] == "mage-fire" and native["changes"] == {"neck": ident} and
                native["iterations"] == 750 and native["seed"] == 3241701 and native["duration"] == 120 and
                native["revision"] == FOREVERSIMS and native["emptySlots"] == [], "Incompatible native replay")
        sample = (r["revision"], r["baseline"], winner["dps"], winner["gainStandardError"], native)
        require(samples.setdefault(ident, sample) == sample, "Result changed across browser configurations")
    require(not expected, "Missing browser configuration")
    a, b = samples[18397], samples[13960]
    require(a[:2] == b[:2], "Different primary controls")
    require((bundle / "FOREVERSIMS-REVISION").read_text().strip() == FOREVERSIMS, "Wrong native revision")
    db = MarketCatalog.load(database)
    engine, profile = preset(bundle / "data", "mage-fire")
    profile.update(iterations=750, seed=3241701, duration=120)
    gear = equipment(engine, profile)
    require(gear["neck"] == 19426, "Unexpected native neck")
    loads = {i: validate_set_change(db, gear, {"neck": i}).values() for i in samples}
    with combat_data(bundle, engine, db, set(samples), loads, placement=("mage-fire", "neck")) as data:
        with Scorer(bundle, data) as scorer:
            def run(item):
                trial = gear | {"neck": item}
                require(EquipLimits(db.items).valid(trial), "Invalid equipment")
                scores = scorer.score(engine, with_gear(engine, profile, trial))["scores"]
                require(len(scores) == 750, "Truncated trial")
                return scores

            series = {i: run(i) for i in [19426, *samples]}
            for i in reversed(series):
                require(series[i] == run(i), "Replay depends on order")
    for item, sample in samples.items():
        native = sample[-1]
        delta = paired(series[19426], series[item], 1)
        require(statistics.mean(series[item]) == native["dps"] and
                statistics.mean(series[19426]) == native["baseline"] and
                delta["dpsPerUnit"] == native["gain"] and delta["standardError"] == native["standardError"],
                "Native scores diverged from DEV")
    diff = paired(series[13960], series[18397], 1)
    # Primary browser results have no covariance. Use the triangle inequality
    # instead of assuming independence across trials with a shared control.
    primary = a[2] - b[2]
    bound = a[3] + b[3]
    require(primary > 1.96 * bound and diff["dpsPerUnit"] > 1.96 * diff["standardError"],
            "Insufficient evidence for a common order")
    return dict(primaryOriginal=6723, nativeOriginal=19426, better=18397, other=13960,
                primaryDifference=primary, primaryStandardErrorUpperBound=bound,
                nativeDifference=diff["dpsPerUnit"], nativePairedStandardError=diff["standardError"],
                reversedReplay=True, seed=3241701, iterations=750, seconds=120)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database", "bundle", "browser"):
        parser.add_argument(key, type=Path)
    print(json.dumps(verify(**vars(parser.parse_args())), indent=2))
