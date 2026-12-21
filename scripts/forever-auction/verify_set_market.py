"""Rebuild both market receipts and validate each set effect by a direct stat edit."""
import argparse
from copy import deepcopy
import json
import math
from pathlib import Path
from statistics import mean, stdev

from auctions import Buyouts
from combat_batches import CombatPool
from loot_sources import add_drops
from market_jobs import demos, import_request
from market_search import run
from player_gear import PlayerGear, SLOTS
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_dev_gear import require
from verify_mixed_snapshot import reduce_snapshot
from verify_pair_effects import digest
from verify_set_delta import subtract


def verify(database,reference,reports,source=None):
    catalog=MarketCatalog.load(database)
    profile=import_request(deepcopy(demos()["mage-fire"]))
    gear=profile["raid"]["parties"][0]["players"][0]["equipment"]["items"]
    gear[4],gear[5],gear[10]={"id":14626},{},{}
    player=PlayerGear(profile,catalog)
    expected=json.loads((reports/"forever-set-market.json").read_bytes())
    path=reports/"forever-set-buyouts.json"
    snapshot=reduce_snapshot(source,catalog,player,(5,10)) if source else json.loads(path.read_bytes())
    require(snapshot["updated"]==expected["marketUpdated"] and snapshot["house"]==expected["house"]==111
            and snapshot["region"]=="eu","Incorrect price snapshot")
    book=Buyouts(snapshot["auctions"],catalog.resolve)
    add_drops(book,["scholomance"],player.faction)
    with CombatPool(reference/"score") as engine:
        result=run(engine,profile,catalog,book,player.faction,10000,[5,10],"quick")
    for key in ("engineRevision","slots","mode","baselineDps","bestValue","bestDps","scored",
                "domainExhausted","visited","candidatesPerSlot","budgetCopper"):
        require(json.loads(json.dumps(result[key]))==expected[key],f"Different {key}")
    profile["simOptions"]=dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
    rows=[]
    with Reference(reference/"score") as engine:
        baseline=engine.score(profile)
        for label in ("bestDps","bestValue"):
            winner=result[label]
            trial=deepcopy(profile)
            items=trial["raid"]["parties"][0]["players"][0]["equipment"]["items"]
            for change in winner["changes"]:
                items[SLOTS.index(change["slot"])]=change["item"]
            active=engine.score(trial)
            effect=expected["setEffects"].get(label)
            require((items[5]=={"id":14629})==bool(effect),"Wrong winner received a set bonus")
            off=engine.score(subtract(trial,[(122,2)])) if effect else active
            effects=[a-b for a,b in zip(active,off,strict=True)]
            without=[a-b for a,b in zip(off,baseline,strict=True)]
            stats=dict(gain=mean(effects),standardError=stdev(effects)/math.sqrt(len(effects)),withoutGain=mean(without))
            require(math.isclose(mean(active),winner["dps"],abs_tol=1e-8,rel_tol=0),"Changed winner")
            if effect:
                require(all(math.isclose(effect[k],v,abs_tol=1e-8,rel_tol=0) for k,v in stats.items()),"Set mismatch")
            samples=dict(before=baseline,after=active,withoutAfter=off,withoutBefore=baseline)
            rows.append(dict(goal=label,gained=[[122,2]] if effect else [],lost=[],baseline=mean(baseline),
                        dps=mean(active),gain=mean([x-y for x,y in zip(active,baseline,strict=True)]),
                        error=stdev([x-y for x,y in zip(active,baseline,strict=True)])/math.sqrt(len(active)),
                        withoutGain=stats["withoutGain"],contribution=stats["gain"],standardError=stats["standardError"],
                        digests={k:digest(v) for k,v in samples.items()},samples=samples))
            print(label,winner["copper"],winner["gain"],stats,flush=True)
    if source:
        path.write_text(json.dumps(snapshot,separators=(",",":"))+"\n")
    proof=dict(rows=rows,revision=expected["revision"],marketUpdated=snapshot["updated"],engine=result["engineRevision"])
    (reports/"forever-set-market-replay.json").write_text(json.dumps(proof,indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ("database","reference","reports"):
        parser.add_argument("--"+key,type=Path,required=True)
    parser.add_argument("--source",type=Path)
    verify(**vars(parser.parse_args()))
