"""Paired equipment probes on the reviewed raid scorer and its stripped controls."""
from copy import deepcopy
import json
from pathlib import Path
import statistics
import subprocess
import sys

from auctions import Buyouts
from loot_sources import add_drops, locations
from raid_engine import check_bundle, combat_catalog, REVISION
from reference_calibrate import Reference
from set_effects import simulate
from variants import MarketCatalog, raid_effects
from verify_drop_equipment import candidates, profiles, Worn


def verify(bundle, database, report, iterations=128):
    check_bundle(bundle)
    catalog = combat_catalog(bundle, MarketCatalog.load(database))
    people = dict(profiles(catalog))
    ids = sorted(row["id"] for row in raid_effects()["items"])
    registered = json.loads(subprocess.check_output([bundle/"registry"],input=json.dumps(ids).encode()))
    zones = [k for k,z in locations().items() if z["kind"]=="raid"]
    book = Buyouts([])
    add_drops(book, zones)
    options = {name:{i:(slot,gear) for i,slot,gear,_ in candidates(p,book)} for name,p in people.items()}
    prefer = {278219:"hunter", 278661:"paladin", 278238:"shaman", 17067:"mage", 278264:"rogue",
              278501:"mage", 278304:"mage", 278229:"mage", 278216:"warrior", 278461:"rogue"}
    result = dict(engine=REVISION, iterations=iterations, items=[], sets=[])
    with Reference(bundle/"score") as engine, Reference(bundle/"stripped") as control:
        for i in ids:
            prefix = prefer.get(i, "warrior" if catalog.items[i]["type"]==13 else "mage")
            names = [name for name,rows in options.items() if i in rows]
            name = min(names,key=lambda n:not n.startswith(prefix))
            slot, gear = options[name][i]
            p = people[name]
            p.request["simOptions"]["iterations"] = iterations
            actual = p.fight(engine, gear)
            request = deepcopy(p.request)
            if control.score(request) != actual or min(actual)<=0:
                raise ValueError(f"Unstable full control {i}")
            if catalog.items[i].get("itemEffects"):
                request["raid"]["parties"][0]["players"][0]["equipment"]["items"][slot]["id"] += 82000000
            other = control.score(request)
            changed = sum(a!=b for a,b in zip(actual,other,strict=True))
            result["items"].append(dict(id=i, spec=name, slot=slot, registered=registered[str(i)],
                changed=changed, meanDelta=statistics.mean(actual)-statistics.mean(other)))
            print(i, name, changed, flush=True)
        for spec, mob, pieces, thresholds in (
            ("mage-fire","MobTypeDragonkin",{12:17064,13:278476},[2]),
            ("warrior-fury","MobTypeHumanoid",{1:18205,3:18204},[2]),
            ("warrior-fury","MobTypeHumanoid",{1:18205,3:18204,14:18203},[2,3])):
            p = people[spec]
            p.request["simOptions"]["iterations"] = iterations
            p.request["encounter"]["targets"][0]["mobType"] = mob
            gear = list(p.original)
            for slot, i in pieces.items():
                gear[slot] = Worn(i)
            if not p.valid(gear):
                raise ValueError(f"Illegal set control {pieces}")
            before = list(gear)
            for slot in pieces:
                before[slot] = Worn()
            actual = p.fight(engine, gear)
            row = simulate(bundle,p.request,before,gear)["gained"]
            if [b["count"] for b in row["bonuses"]] != thresholds or actual==row["scores"]:
                raise ValueError(f"Set control failed {pieces}: {row['bonuses']}")
            result["sets"].append(dict(pieces=pieces,bonuses=row["bonuses"],
                meanDelta=statistics.mean(actual)-statistics.mean(row["scores"])))
    report.write_text(json.dumps(result,indent=2)+"\n")


if __name__ == "__main__":
    verify(*map(Path,sys.argv[1:4]), **({"iterations":int(sys.argv[4])} if sys.argv[4:] else {}))
