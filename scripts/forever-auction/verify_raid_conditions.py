"""Activate incoming attacks or Beast targeting independently of the ordinary raid probes."""
from copy import deepcopy
import json
from pathlib import Path
import statistics
import sys

from player_gear import Worn
from raid_engine import check_bundle, combat_catalog
from variants import MarketCatalog
from reference_calibrate import Reference
from verify_drop_equipment import profiles


def verify(bundle, database, report, iterations=750):
    check_bundle(bundle)
    catalog = combat_catalog(bundle, MarketCatalog.load(database))
    people = dict(profiles(catalog))
    rows = []
    with Reference(bundle/"score") as engine, Reference(bundle/"stripped") as control:
        for i, spec, slot in [(278216,"warrior-fury",15),(278506,"warrior-fury",10),
                              (278278,"paladin-retribution",16),(278963,"shaman-elemental",16)]:
            p = people[spec]
            p.request["simOptions"]["iterations"] = iterations
            if slot == 16:
                p.request["encounter"]["targets"][0]["mobType"] = "MobTypeBeast"
            else:
                p.request["raid"]["tanks"] = [dict(type="Player",index=0)]
            gear = list(p.original)
            gear[slot] = Worn(i)
            if not p.valid(gear) or slot not in p.eligible_slots(catalog.items[i]):
                raise ValueError(f"Invalid control {i}")
            actual = p.fight(engine,gear)
            q = deepcopy(p.request)
            q["raid"]["parties"][0]["players"][0]["equipment"]["items"][slot]["id"] += 82000000
            other = control.score(q)
            changed = sum(a!=b for a,b in zip(actual,other,strict=True))
            if slot!=16 and not changed:
                raise ValueError(f"No response to incoming attacks: {i}")
            rows.append(dict(id=i,spec=spec,scenario="beast" if slot==16 else "incoming",
                             iterations=iterations,changed=changed,meanDelta=statistics.mean(actual)-statistics.mean(other)))
            print(rows[-1],flush=True)
    report.write_text(json.dumps(rows,indent=2)+"\n")


if __name__=="__main__":
    verify(*map(Path,sys.argv[1:4]))
