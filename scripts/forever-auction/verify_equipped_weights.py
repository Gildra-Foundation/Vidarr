"""Check equipped stat enchants and the shared 32-fight prefix against WoWSims."""
import argparse
from copy import deepcopy
from pathlib import Path

from combat_batches import CombatPool
from market_jobs import demos
from market_search import import_request
from player_gear import PlayerGear, Worn
from reference_calibrate import perturb
from variants import MarketCatalog


def verify(pool,catalog,doc):
    q = import_request(doc)
    q["simOptions"] = dict(iterations=32,randomSeed="5230487",useLabeledRands=True)
    player = PlayerGear(q,catalog)
    tests = {}
    for slot,worn in enumerate(player.original):
        if not worn.enchant:
            continue
        effect = player.enchant_effect(worn)
        if not any(effect.get("stats",())) or any(effect.get(k) for k in (
                "enchantEffects","procKind","procRate","weaponDamage","pseudoStats")):
            continue
        trial = deepcopy(q)
        trial["raid"]["parties"][0]["players"][0]["equipment"]["items"][slot].pop("enchant")
        stats = player.ranking_stats(Worn(worn.base,worn.suffix))
        for i,value in player.ranking_stats(worn).items():
            difference = value-stats.get(i,0)
            if difference:
                trial = perturb(trial,i,difference)
        tests[slot,worn.enchant] = trial
    long = dict(q,simOptions=dict(q["simOptions"],iterations=750))
    baseline,short,*samples = pool.score_many([long,q,*tests.values()])
    if not tests or baseline[:32]!=short:
        raise ValueError("Missing enchant controls or incompatible paired baseline")
    for pair,values in zip(tests,samples,strict=True):
        if values!=short:
            raise ValueError(f"Unequal fights for slot and enchant {pair}")
    return len(samples)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database",type=Path)
    parser.add_argument("binary",type=Path)
    args = parser.parse_args()
    catalog = MarketCatalog.load(args.database)
    with CombatPool(args.binary) as pool:
        for name,document in demos().items():
            print(name,verify(pool,catalog,document),flush=True)
