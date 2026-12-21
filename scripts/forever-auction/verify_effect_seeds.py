"""Recheck the three imprecise mean effects without selecting a more favorable result."""
import argparse
import json
from pathlib import Path

from variants import MarketCatalog
from verify_dev_gear import require
from verify_effect_disagreements import COUNT, SEED, native, primary, select

SEEDS = (SEED+100000,SEED+200000,SEED+300000)


def run(database,screen,bundle,reference,diagnostic,folder):
    catalog = MarketCatalog.load(database)
    selected = select(screen)
    groups = {}
    for name in ("primary","native"):
        rows = [json.loads(line) for line in (folder/(name+".jsonl")).read_text().splitlines()]
        require(len(rows)==len(selected) and {r["id"] for r in rows}==selected.keys(),"Incomplete initial trials")
        groups[name] = {r["id"]:selected[r["id"]] for r in rows if r["identicalFights"]<COUNT
                        and abs(r["dpsPerUnit"])<=1.96*r["standardError"]}
    require(set(groups["primary"])=={11086,17943} and set(groups["native"])=={13408},"Unexpected seed domain")
    with (folder/"seeds.jsonl").open("x") as stream:
        for seed in SEEDS:
            for name in groups:
                records = (primary(catalog,groups[name],reference,seed) if name=="primary"
                           else native(catalog,groups[name],bundle,diagnostic,seed))
                for row in records:
                    stream.write(json.dumps(row | dict(seed=seed,engine=name,iterations=COUNT),
                                            separators=(",",":"),allow_nan=False)+"\n")
                    stream.flush()
                    print(seed,row["id"],row["dpsPerUnit"],flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","screen","bundle","reference","diagnostic","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    run(**vars(parser.parse_args()))
