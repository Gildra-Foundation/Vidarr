"""Check actual native tick timing, resource capping, stat injection and DPS replay."""
import argparse
import json
from math import isclose, isfinite
from pathlib import Path
from statistics import mean
import subprocess

from auctions import with_gear
from calibrate import digest, Scorer, SLOTS
from native_loot import catalog_data, validate_set_change
from native_regen import REVISIONS
from native_second_wind import ITEM, PATCH, SPECS, project
from variants import MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls, neutral_data


def events(lines):
    starts = ticks = 0
    restored = 0.0
    for line in lines.splitlines():
        kind, *args = line.split()
        values = list(map(float, args))
        require(all(map(isfinite, values)), "Non-finite resource")
        if kind == "start":
            start, mana, cap = values
            require(0 <= start < 120 and cap-mana >= 630 and ticks == starts*10,
                    "Early activation or incomplete previous use")
            starts += 1
        else:
            t, before, after, cap = values
            require(kind == "tick" and ticks < starts*10 and t < 120
                    and isclose(t, start + ticks % 10 + 1, abs_tol=1e-6)
                    and isclose(after, min(before+63, cap)), "Incorrect mana tick")
            restored += after-before
            ticks += 1
    require(starts == 750 and ticks == 7500 and 0 < restored <= ticks*63+1e-6, "Incomplete native effect")
    return dict(casts=starts, events=ticks, actual=restored)


def measure(database, bundle, meter, output):
    catalog = MarketCatalog.load(database)
    require((bundle/"MANA-REVISION").read_text().strip() == PATCH, "Different mana model")
    rows = []
    slot = "trinket2"
    for spec, (engine, profile, original, _) in controls(bundle, catalog):
        if spec not in SPECS:
            continue
        profile.update(iterations=750, duration=120, seed=3241701)
        gear = validate_set_change(catalog, original, {slot: ITEM})
        row = project(catalog, spec, engine, gear, slot)
        trial = with_gear(engine, profile, gear)
        with (catalog_data(bundle, engine, {ITEM}, [row]) as data,
              neutral_data(data, {ITEM}) as blank,
              Scorer(bundle, data) as scorer, Scorer(bundle, blank) as neutral):
            result = scorer.score(engine, trial)
            injected = neutral.score(engine, trial, dict(slot=SLOTS[slot], changes=row["stats"]))
            probe = subprocess.run([meter/"gildra_score", data], capture_output=True, check=True,
                                   input=json.dumps(dict(engine=engine, profile=trial))+"\n", text=True, timeout=60)
            observed = json.loads(probe.stdout)
            require(result == injected == observed and min(result["scores"]) > 0, "Different mana replay")
            counters = events(probe.stderr)
        with (catalog_data(bundle, engine, {ITEM}, [dict(row, effects=[])]) as data,
              Scorer(bundle, data) as scorer):
            stripped = scorer.score(engine, trial)
        rows.append(dict(spec=spec, slot=slot, row=digest(row), trial=digest(trial), after=digest(result),
                         stripped=digest(stripped), injected=digest(injected), diagnostic=digest(observed),
                         delta=mean(result["scores"])-mean(stripped["scores"]), **counters))
        print(spec, rows[-1]["delta"], counters, flush=True)
    require(len(rows) == len(SPECS), "Missing classes")
    output.write_text(json.dumps(dict(**REVISIONS, patch=PATCH, rows=rows), indent=2)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database", "bundle", "meter", "output"):
        parser.add_argument("--"+name, type=Path, required=True)
    measure(**vars(parser.parse_args()))
