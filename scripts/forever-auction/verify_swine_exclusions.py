"""Check actual native rejection paths with alternate seeds, lengths, families and set losses."""
import argparse
import json
from pathlib import Path

from market_jobs import demos
from native_loot import compare
from variants import MarketCatalog
from verify_dev_gear import require
from verify_ironweave_ranking import inputs
from verify_swine_search import SPECS, body


def measure(database,bundle,output):
    catalog = MarketCatalog.load(database)
    results = []
    for spec in SPECS:
        cases = dict.fromkeys(("changed-seed","changed-iterations","changed-family"),"Unverified glove comparison")
        if spec in ("paladin-retribution","rogue-combat","warrior-fury"):
            cases["changed-family"] = "Unverified Hand of Justice control"
        if spec in ("rogue-combat","warrior-fury"):
            cases["occupied-set"] = "Unverified set definition or equipment"
        for scenario,expected in cases.items():
            request = body(spec)
            if scenario=="occupied-set":
                request["profile"] = demos()[spec]
            if scenario=="changed-family":
                request["profile"]["encounter"]["targets"][0].update(mobType="MobTypeBeast",creatureFamily=7)
            player,book = inputs(spec,catalog,lambda _:request)
            try:
                compare(bundle,spec,player,book,[dict(slot="Hands",item={"id":10760})],
                        empty=scenario!="occupied-set",iterations=749 if scenario=="changed-iterations" else 750,
                        seed=1000 if scenario=="changed-seed" else 3241701)
            except ValueError as exc:
                require(str(exc)==expected,"Unexpected glove rejection")
                results.append([spec,scenario,str(exc)])
            else:
                raise ValueError("Unverified glove comparison was accepted")
    require(len(results)==20,"Missing rejection")
    output.write_text(json.dumps(results,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database","bundle","output"):
        parser.add_argument("--"+key,type=Path,required=True)
    measure(**vars(parser.parse_args()))
