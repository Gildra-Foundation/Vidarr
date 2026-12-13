"""Measure primary spell piercing across eligible Forever drops without altering search rankings."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
from statistics import mean
import subprocess

from calibrate import digest
from inventory import WOWSIMS
from loot_sources import locations
from market_jobs import demos, import_request
from market_stats import INVENTORY
from player_gear import PlayerGear
from reference_calibrate import Reference, perturb
from variants import CATALOG_SHA256, MarketCatalog
from verify_bonus_armor import read_stats
from verify_dev_gear import require

STAT = INVENTORY["marketStatIndices"]["StatSpellPiercing"]


def measure(database,reference,stats,report):
    catalog = MarketCatalog.load(database)
    for path in (reference,stats):
        require((path/"WOWSIMS-REVISION").read_text().strip()==WOWSIMS,"Unexpected revision")
    amounts = {}
    for zone in locations().values():
        for drop in zone["drops"]:
            ident = drop["id"]
            amount = catalog.items[ident]["scalingOptions"]["0"].get("stats",{}).get(str(STAT))
            if amount:
                require(type(amount) is int and amount>0,"Invalid spell piercing")
                amounts[ident] = amount
    require(len(amounts)==19,"Changed spell piercing domain")
    rows, skipped, edges, paired = [], [], [], []
    with (Reference(reference/"score") as engine, subprocess.Popen([stats/"stats"],stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,text=True) as proc):
        try:
            for spec,raw in sorted(demos().items()):
                base = import_request(raw)
                base["simOptions"] = dict(iterations=64,randomSeed="3241701",useLabeledRands=True)
                player = PlayerGear(base,catalog)
                start = read_stats(proc,base)[STAT]
                scores = {}
                for total in (0,5,6):
                    q = perturb(base,STAT,total-start) if start!=total else base
                    require(read_stats(proc,q)[STAT]==total,"Changed threshold")
                    scores[total] = engine.score(q)
                edges.append(dict(spec=spec,initial=start,hashes={v:digest(s) for v,s in scores.items()},
                                  means={v:mean(s) for v,s in scores.items()}))
                for i,amount in sorted(amounts.items()):
                    for index in player.eligible_slots(catalog.items[i]):
                        trial = deepcopy(base)
                        items = trial["raid"]["parties"][0]["players"][0]["equipment"]["items"]
                        items[index] = {"id":i}
                        alternate = False
                        try:
                            p = PlayerGear(trial,catalog)
                            require(p.valid(p.original),"Illegal trial")
                        except ValueError as exc:
                            alternate = True
                            skipped.append([spec,i,index,str(exc)])
                            # Recheck the rejected combination on a separate legal loadout.
                            # Only the tested stat changes between each pair of fights.
                            if i==18695 and index==15:
                                items[14] = {"id":22384 if spec=="paladin-retribution" else 13964}
                            elif i==273040 and index==14 and spec=="warrior-fury":
                                items[15] = {}
                            else:
                                raise
                            p = PlayerGear(trial,catalog)
                            require(p.valid(p.original),"Illegal alternate loadout")
                        minus = perturb(trial,STAT,-amount,index)
                        full, removed = (read_stats(proc,q)[STAT] for q in (trial,minus))
                        require(full-removed==amount,"Inactive slot probe")
                        a,b = engine.score(trial),engine.score(minus)
                        require(len(a)==len(b)==64 and min(a)>0 and min(b)>0,"Invalid fight samples")
                        entry = dict(spec=spec,id=i,slot=index,full=full,removed=removed,amount=amount,
                                         direct=digest(a),without=digest(b),changed=sum(x!=y for x,y in zip(a,b,strict=True)),
                                         delta=mean(x-y for x,y in zip(a,b,strict=True)))
                        if alternate:
                            paired.append(dict(entry,hands=items[14:16]))
                        else:
                            rows.append(entry)
                print(spec,start,len(rows),flush=True)
        finally:
            proc.stdin.close()
    require(proc.returncode==0,"Stats failed")
    require(len(edges)==9 and all(r["hashes"][0]==r["hashes"][5]!=r["hashes"][6] for r in edges),
            "Review spell piercing threshold")
    require(len(rows)==149 and len(paired)==len(skipped)==7 and
            {r["id"] for r in rows+paired if r["changed"]}==set(amounts) and
            all((r["full"]>=6)==bool(r["changed"]) for r in rows+paired),"Review spell piercing response")
    report.write_text(json.dumps(dict(catalog=CATALOG_SHA256,reference=WOWSIMS,amounts=amounts,
                                      edges=edges,rows=rows,skipped=skipped,paired=paired),indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database","reference","stats","report"):
        parser.add_argument("--"+key,type=Path,required=True)
    measure(**vars(parser.parse_args()))
