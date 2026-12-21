"""Cross-check Dal'Rend's two-piece aura and bonus armor on every dual-wield control."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
from statistics import mean
import subprocess

from calibrate import digest, paired
from inventory import WOWSIMS
from market_jobs import demos, import_request
from native_armor import ARMOR, BONUS
from player_gear import PlayerGear
from reference_calibrate import Reference, perturb
from set_effects import simulate
from variants import CATALOG_SHA256, MarketCatalog
from verify_bonus_armor import read_stats
from verify_dev_gear import require

PAIR = (12940, 12939)
NAME = "Dal'Rend's Arms"


def verify(database, reference, stats, report):
    for bundle in (reference, stats):
        require((bundle/"WOWSIMS-REVISION").read_text().strip() == WOWSIMS, "Wrong reference")
    catalog = MarketCatalog.load(database)
    require({i for i, r in catalog.items.items() if r.get("setId") == 41 or r.get("setName") == NAME}
            == set(PAIR), "Unexpected membership")
    rows = {}
    with Reference(reference/"score") as engine, subprocess.Popen(
            [stats/"stats"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as proc:
        for spec in ("warrior-fury", "hunter-marksmanship", "rogue-combat"):
            request = import_request(deepcopy(demos()[spec]))
            request["simOptions"] = dict(iterations=750, randomSeed="3241701", useLabeledRands=True)
            gear = request["raid"]["parties"][0]["players"][0]["equipment"]["items"]
            gear[14:16] = [{"id": 12584}, {"id": 18838}]
            before = PlayerGear(deepcopy(request), catalog)
            gear[14:16] = [{"id": i} for i in PAIR]
            after = PlayerGear(request, catalog)
            require(before.valid(before.original) and after.valid(after.original), "Illegal comparison")
            control = simulate(reference, request, before.original, after.original)
            require(control["lost"]["bonuses"] == [] and control["gained"]["bonuses"] ==
                    [dict(id=41, count=2, name=NAME)], "Different set threshold")
            enabled = engine.score(request)
            # Spell 14056 grants both melee and ranged power. Remove both
            # while leaving every item and the set aura in place.
            minus = engine.score(perturb(perturb(request, 14, -50), 15, -50))
            require(control["gained"]["scores"] == minus and min(minus) > 0 and enabled != minus,
                    "Unexpected contribution of spell 14056")
            full = read_stats(proc, request)
            removed = [perturb(request, field, -100, 15) for field in (ARMOR, BONUS)]
            armor = [full[ARMOR] - read_stats(proc, r)[ARMOR] for r in removed]
            require(armor == [100, 100 if spec == "warrior-fury" else 0], "Recheck armor mechanics")
            armor_scores = [engine.score(r) for r in removed]
            require(armor_scores[0] == armor_scores[1], "Different outgoing damage after armor change")
            rows[spec] = dict(armor=armor, armorSamples=list(map(digest, armor_scores)),
                              enabled=digest(enabled), disabled=digest(control["gained"]["scores"]),
                              minus=digest(minus), dps=mean(enabled), **paired(minus, enabled, 1))
            print(spec, armor, rows[spec]["dpsPerUnit"], flush=True)
        proc.stdin.close()
    require(proc.returncode == 0, "Stats probe failed")
    report.write_text(json.dumps(dict(reference=WOWSIMS, catalog=CATALOG_SHA256,
                                      setId=41, spell=14056, rows=rows), indent=2)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database", "reference", "stats", "report"):
        parser.add_argument("--"+name, type=Path, required=True)
    verify(**vars(parser.parse_args()))
