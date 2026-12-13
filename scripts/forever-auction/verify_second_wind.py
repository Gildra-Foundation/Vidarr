"""Measure Second Wind independently of DPS on the pinned raid and a mountainous control."""
import argparse
import json
from math import isfinite
from pathlib import Path
from statistics import mean
import subprocess

from calibrate import digest
from market_jobs import demos, import_request
from native_regen import REVISIONS
from player_gear import PlayerGear
from variants import MarketCatalog
from verify_dev_gear import require
from verify_utility import primary


def check(spec, area, casts, events, gain, actual):
    require(type(casts) is type(events) is int and area in (0, 2)
            and all(type(n) in (float, int) and isfinite(n) for n in (gain, actual)),
            "Invalid Second Wind counters")
    if spec in ("rogue-combat", "warrior-fury"):
        require(casts == events == gain == actual == 0, "Mana given to a non-mana class")
        return
    require(0 < casts <= 750 and 0 < events <= 10 * casts and 0 < actual <= gain
            and gain == events * (126 if area else 63), "Incorrect Second Wind ticks")


def run(binary, request):
    p = subprocess.run([binary], input=json.dumps(request)+"\n", text=True,
                       capture_output=True, check=True, timeout=120)
    scores = json.loads(p.stdout)["scores"]
    require(len(scores) == 750 and all(map(isfinite, scores)), "Incomplete combat samples")
    return scores, p.stderr


def measure(database, reference, control, output):
    catalog = MarketCatalog.load(database)
    revision = (reference/"WOWSIMS-REVISION").read_text().strip()
    require(revision == (control/"WOWSIMS-REVISION").read_text().strip()
            == REVISIONS["reference"], "Different engine")
    rows = []
    for spec, demo in demos().items():
        player = PlayerGear(import_request(demo), catalog)
        for index in player.eligible_slots(catalog.items[11819]):
            for area in (0, 2):
                q = primary(player, index, 11819)
                q["simOptions"]["iterations"] = 750
                if area:
                    q["encounter"]["areaTypes"] = [area]
                scores, stderr = run(reference/"score-mana", q)
                counters = json.loads(stderr)
                check(spec, area, **counters)
                require(scores == run(reference/"score", q)[0], "Instrumentation changed scores")
                request = digest(q)
                q["raid"]["parties"][0]["players"][0]["equipment"]["items"][index]["id"] += 82000000
                stripped, _ = run(control/"score-effect", q)
                changed = sum(a != b for a, b in zip(scores, stripped, strict=True))
                require(changed == 0 or counters["events"] > 0, "Unexplained effect")
                rows.append(dict(spec=spec, slot=index, area=area, request=request,
                                 scores=digest(scores), stripped=digest(stripped), changed=changed,
                                 delta=mean(scores)-mean(stripped), **counters))
                print(spec, index, area, changed, flush=True)
    require(len(rows) == 36, "Missing class, area or trinket")
    output.write_text(json.dumps(dict(reference=revision, iterations=750, rows=rows), indent=2)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database", "reference", "control", "output"):
        parser.add_argument("--"+name, type=Path, required=True)
    measure(**vars(parser.parse_args()))
