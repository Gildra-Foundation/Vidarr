"""Offline dev release. Compare quick/full and replay winners without caches or split streams."""
from copy import deepcopy
import json
import math
import os
from pathlib import Path
import statistics
import sys
import tempfile
import time

from auctions import Buyouts
from combat_batches import CombatPool
from loot_sources import add_drops
from market_jobs import Jobs, WeightCache, demos
from market_search import domains, import_request, run
from player_gear import PlayerGear, SLOTS
import raid_engine
from reference_calibrate import Reference
from variants import MarketCatalog


def main():
    bundle=raid_engine.BUNDLE
    catalog=raid_engine.combat_catalog(bundle,MarketCatalog.load(Path(os.environ["FOREVER_DATABASE"])))
    locations=["hyjal-summit","barrow-deeps","onyxias-lair","scholomance"]
    with tempfile.TemporaryDirectory() as state, CombatPool(bundle/"score") as engine, Reference(bundle/"score") as direct:
        jobs=Jobs(state)
        jobs.initialize()
        wide = "--wide" in sys.argv
        names = ["druid-balance", "mage-fire", "priest-shadow", "hunter-marksmanship"] if wide else sorted(demos())
        for index,name in enumerate(names):
            request=import_request(deepcopy(demos()[name]))
            player=PlayerGear(request,catalog)
            book=Buyouts([],catalog.resolve)
            add_drops(book,locations,player.faction)
            options=domains(player,book,list(range(17)),0)
            pairs=[(len(a)*len(b),[i,j]) for i,a in options.items() for j,b in options.items()
                   if i<j and min(len(a),len(b))>1 and (72<len(a)*len(b)<=180 if wide else len(a)*len(b)<=40)]
            # Rotate target sizes by profile, choose before any scores are known.
            target=80 if wide else (12,24,36)[index%3]
            size,slots=min(pairs,key=lambda p:abs(p[0]-target))
            cache=WeightCache(jobs,name,raid_engine.REVISION)
            for mode in ("quick","full"):
                start=time.monotonic()
                result=run(engine,request,catalog,book,3,0,slots,mode,weight_cache=None if wide else cache,direct_small=True,set_bundle=bundle)
                seconds=time.monotonic()-start
                if mode=="quick":
                    quick=result
                    fast=seconds
            assert result["domainExhausted"]
            assert result["quickComparison"]["bestDps"]==quick["bestDps"]
            gap=100*(result["bestDps"]["dps"]-quick["bestDps"]["dps"])/result["bestDps"]["dps"]
            for row in (quick["bestDps"],result["bestDps"]):
                replay=deepcopy(request)
                replay["simOptions"]=dict(iterations=750,randomSeed=str(result["seed"]),useLabeledRands=True)
                items=replay["raid"]["parties"][0]["players"][0]["equipment"]["items"]
                for change in row["changes"]:
                    slot=SLOTS.index(change["slot"])
                    assert slot in slots
                    items[slot]=change["item"] or {}
                assert row["copper"]==0
                assert math.isclose(statistics.mean(direct.score(replay)),row["dps"],abs_tol=1e-8)
            print(json.dumps(dict(profile=name,slots=slots,domain=size,gap=gap,quickSeconds=round(fast,3),
                                  independent=wide,fullAfterQuick=round(seconds,3),quickGain=quick["bestDps"]["gain"],gain=result["bestDps"]["gain"],
                                  scored=quick["scored"],fullScored=result["scored"])),flush=True)
            assert abs(gap)<=1, (name,gap)


if __name__=="__main__":
    main()
