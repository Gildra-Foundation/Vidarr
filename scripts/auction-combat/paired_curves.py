"""Measure full and partially overlapping Forever response grids with real SQLite."""
import argparse
import gzip
import importlib.util
import json
from pathlib import Path
import resource
import sys
import tempfile
import time

from forever_control import Meter, MarketCatalog, combat_cpu, demos, digest, market_book, pin_catalog
from paired_combat import summary
import gear_core
import market_search
from market_jobs import Jobs, WeightCache
import stat_curves


def grids(binary, catalog, snapshots):
    profile = demos()["warrior-fury"]
    profile["raid"]["parties"][0]["players"][0]["equipment"]["items"][1] = {}
    _,player = market_search.combat_player(profile,catalog,None,750,3241701)
    with Meter(binary) as scorer:
        weights,_ = market_search.slopes(scorer,player.request)
    axes = []
    for path,budgets in zip(snapshots,[(10000,100),(10000,)],strict=True):
        with gzip.open(path) as source:
            data=json.load(source)
        book = market_book(data,catalog,False,encoded=json.dumps(data,separators=(",",":")).encode())
        for gold in budgets:
            with gear_core.prepare(player,book,list(range(17)),gold*10000,None) as native:
                _,design=gear_core.designs(native.ranges(weights),weights,stat_curves.RATINGS,stat_curves.MAX_AXES)
                axes.append(design)
    return player.request, market_search.calibration_key(player,market_search.FIELDS), axes


def measure(binary, module, request, identity, axes):
    results=[]
    with tempfile.TemporaryDirectory() as state:
        jobs=Jobs(state)
        jobs.initialize()
        cache=WeightCache(jobs,"control","pinned")
        for design in axes:
            cpu=combat_cpu()+time.process_time()
            start=time.perf_counter()
            with Meter(binary) as scorer:
                curves,_,_,cost=module.calibrate(scorer,request,design,identity,cache,lambda *_:None)
            elapsed=time.perf_counter()-start
            if cost!=sum(scorer.fights.values()):
                raise ValueError("Incorrect billed fight count")
            results.append(dict(seconds=elapsed,cpu=combat_cpu()+time.process_time()-cpu,
                fights=cost,requests=sum(scorer.calls.values()),signature=digest([c.record() for c in curves])))
    return results


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary",type=Path)
    parser.add_argument("database",type=Path)
    parser.add_argument("previous",type=Path)
    parser.add_argument("snapshots",type=Path,nargs=2)
    args=parser.parse_args()
    spec=importlib.util.spec_from_file_location("previous_curves",args.previous)
    previous=importlib.util.module_from_spec(spec)
    sys.modules[spec.name]=previous
    spec.loader.exec_module(previous)
    gear_core.require_library()
    catalog=MarketCatalog.load(args.database)
    with pin_catalog(catalog):
        controls=grids(args.binary,catalog,args.snapshots)
        reference=None
        timings=[[[],[]] for _ in controls[2]]
        for i in range(5):
            for side in (i%2,1-i%2):
                rows=measure(args.binary,(previous,stat_curves)[side],*controls)
                signatures=[r["signature"] for r in rows]
                if reference is not None and reference!=signatures:
                    raise ValueError("Changed curve or confidence bound")
                reference=signatures
                for times,row in zip(timings,rows,strict=True):
                    times[side].append(row["seconds"])
                print(json.dumps(dict(pair=i,side=side,rows=rows,
                    clientPeakKiB=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                    childPeakKiB=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)),flush=True)
        print(json.dumps([summary(*times) for times in timings]))


if __name__=="__main__":
    main()
