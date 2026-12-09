"""Measure the Ironweave pair and detect incomplete higher-tier reports from the pinned comparator."""
import argparse
import json
from pathlib import Path
from statistics import mean

from calibrate import digest
from native_sets import RULES
from player_gear import Worn
from reference_calibrate import Reference
from set_effects import membership, simulate, summarize
from variants import MarketCatalog
from verify_dev_gear import require
from verify_ironweave_ranking import inputs


def verify(database,bundle,report):
    catalog = MarketCatalog.load(database)
    player,_ = inputs("pair",catalog)
    baseline = list(player.original)
    # Start with exactly one set piece. Remove unrelated pieces from all
    # prospective slots before measuring either side of the transition.
    pieces = (22313,22311,22303,22301,22304)
    for ident in pieces:
        baseline[catalog.items[ident]["type"]-1] = Worn()
    variants = {1:tuple(baseline)}
    for count,ident in enumerate(pieces,2):
        baseline[catalog.items[ident]["type"]-1] = Worn(ident)
        variants[count] = tuple(baseline)
    require(all(player.valid(g) and membership(catalog,g)[520]==n for n,g in variants.items()),"Wrong membership")
    rows = []
    with Reference(bundle/"score") as direct:
        scores = {n:player.fight(direct,g) for n,g in variants.items()}
        for left,right in ((1,2),(2,3),(3,4),(4,5),(5,6),(1,4),(6,2)):
            before,after = variants[left],variants[right]
            raw = simulate(bundle,player.request,before,after)
            a,b = sorted((left,right))
            expected = [n for n in RULES["520"]["modeledCounts"] if a<n<=b]
            missing = [n for n in RULES["520"]["unsupportedCounts"] if a<n<=b]
            observed = sorted(r["count"] for k in ("lost","gained") for r in raw[k]["bonuses"] if r["id"]==520)
            require(expected==observed,"Unexpected modeled thresholds")
            result = summarize(raw,scores[left],scores[right],membership(catalog,before),membership(catalog,after))
            print(left,right,observed,missing,flush=True)
            rows.append(dict(left=left,right=right,observed=observed,missing=missing,
                             before=digest(scores[left]),after=digest(scores[right]),
                             gain=mean(scores[right])-mean(scores[left]),rawComparison=result))
    report.write_text(json.dumps(rows,indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    verify(**vars(parser.parse_args()))
