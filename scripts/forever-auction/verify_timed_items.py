"""Cross-check on-use windows, conditional damage and electroshock counters per fight."""
import argparse
import json
from pathlib import Path
from statistics import mean

from auctions import with_gear
from calibrate import digest, Scorer
from native_cast_items import TIMED, project
from native_loot import catalog_data, validate_set_change
from native_mobs import targeted
from variants import MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls


def counters(i, rolls):
    require(len(rolls) == 750, "Missing fight counters")
    casts = hits = damage = 0
    for head, flame, rolls_row, shock, strike, burn in rolls:
        require({13937: bool(head), 280071: bool(flame), 280032: bool(rolls_row or shock),
                 274609: bool(strike or burn)} == {key: key == i for key in TIMED}, "Crossed counters")
        if i in (13937, 280071):
            require((head or flame)["casts"] == 1 and (not flame or flame["hits"] == 1),
                    "Missing use or expiry")
        elif i == 274609:
            require(strike["casts"] == 1 and strike["hits"] + strike["misses"] == 1
                    and (burn or {}).get("hits", 0) == 5 * strike["hits"], "Wrong burn ticks")
            damage += strike["damage"] + (burn or {}).get("damage", 0)
            hits += strike["hits"]
        else:
            require(rolls_row and rolls_row["casts"] > 0 and
                    0 <= (shock or {}).get("casts", 0) <= rolls_row["hits"] <= rolls_row["casts"],
                    "Invalid opportunity count")
            casts += rolls_row["casts"]
            hits += rolls_row["hits"]
            if shock:
                require(shock["hits"] + shock["misses"] == shock["casts"], "Wrong shock outcomes")
                damage += shock["damage"]
    if i == 280032:
        shocks = sum((r[3] or {}).get("casts", 0) for r in rolls)
        for actual, total, p in ((hits, casts, .15), (shocks, hits, .75)):
            require(total > 0 and abs(actual-total*p) < 5*(total*p*(1-p))**.5, "Shock rate drift")
    if i in (274609, 280032):
        require(damage > 0 and hits > 0, "No item damage")
    return damage


def measure(database, bundle, probe, folder):
    require(bundle.resolve() != probe.resolve(), "Independent diagnostic build required")
    catalog = MarketCatalog.load(database)
    profiles = dict(controls(bundle, catalog))
    results = []
    for i in TIMED:
        ref, base = [json.loads((folder / k / f"{i}.json").read_bytes()) for k in ("ref", "native")]
        spec, slot = ref["spec"], ref["slot"]
        engine, profile, original, _ = profiles[spec]
        profile = profile | dict(iterations=750, duration=120, seed=3241701)
        if slot != "main_hand":
            original = original | {slot: 0}
        if catalog.items[i].get("mobTypes"):
            profile = targeted(profile, engine, 3)
        gear = validate_set_change(catalog, original, {slot: i})
        trial = with_gear(engine, profile, gear)
        row = project(catalog, i, spec, slot, gear)
        require(base["trial"] == digest(trial) and base["row"] == digest(row | dict(effects=[]))
                and ref["primary"] != ref["stripped"] and base["item"] == ref["item"] == digest(catalog.items[i]),
                "Different inputs")
        with catalog_data(bundle, engine, {i}, [row]) as data, Scorer(probe, data) as counter:
            observed = counter.score(engine, trial)
            rolls = observed.pop("timed")
            require(not any(any(x) for x in observed.pop("caster")) and observed.pop("starts") == 750
                    and observed.pop("attempts") == 0 and
                    observed.pop("placement")["ids"] == [v for v in gear.values() if v], "Wrong placement")
            with Scorer(bundle, data) as direct:
                require(direct.score(engine, trial) == observed, "Diagnostic changed results")
        require(len(observed["scores"]) == 750 and digest(observed) != base["after"], "Inactive item")
        damage = counters(i, rolls)
        delta = mean(observed["scores"]) - base["dps"]
        print(i, "native", delta, "primary", ref["dpsPerUnit"], "damage", damage, flush=True)
        results.append(dict(id=i, spec=spec, slot=slot, trial=digest(trial), item=ref["item"],
                            row=digest(row), after=digest(observed), damage=damage, delta=delta, rolls=rolls))
    (folder / "timed.json").write_text(json.dumps(results) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database", "bundle", "probe", "folder"):
        parser.add_argument("--"+key, type=Path, required=True)
    measure(**vars(parser.parse_args()))
