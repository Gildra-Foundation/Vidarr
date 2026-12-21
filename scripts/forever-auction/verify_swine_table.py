"""Restrict Swine Fists to the exact neutral NPC and six measured projections."""
import argparse
import json
from pathlib import Path

from native_justice import PATCH
from native_regen import REVISIONS
from native_utility import ENCOUNTER
from verify_dev_gear import require
from verify_swine_search import SPECS


def build(folder):
    def read(name):
        return json.loads((folder/(name+".json")).read_bytes())
    controls = read("family")
    require(len(controls)==12 and {(r["spec"],r["family"]) for r in controls}
            =={(s,f) for s in SPECS for f in (0,7)}, "Incomplete creature-family matrix")
    repeat = read("replication")
    require(repeat["spec"]=="druid-balance" and repeat["family"]==7 and repeat["samples"]==12000
            and [r["seed"] for r in repeat["batches"]]==[str(7340000+i*1000) for i in range(16)]
            and repeat["dpsPerUnit"]>1.96*repeat["standardError"],"Inconclusive druid replication")
    for r in controls:
        if r["family"]==7:
            measured = repeat if r["spec"]=="druid-balance" else r
            require(r["full"]!=r["stripped"] and measured["dpsPerUnit"]>1.96*measured["standardError"],
                    "No confirmed Swine effect")
        else:
            require(r["full"]==r["stripped"] and r["identicalFights"]==750,"Wrong family activated")
    metadata = dict(**REVISIONS,patch=PATCH,encounter=ENCOUNTER)
    rows = {}
    for name in ("proof","vacant"):
        proof = read(name)
        require(all(proof.get(k)==v for k,v in metadata.items()), "Different engine")
        for r in proof["rows"]:
            spec = r["spec"]
            require(spec not in rows and (name=="vacant")== (spec in ("rogue-combat","warrior-fury"))
                    and r["id"]==10760 and r["slot"]=="hands" and r["effects"]==[1293782]
                    and r["primary"]==r["stripped"] and r["after"]==r["diagnostic"]==r["injected"]
                    and r["samples"]==r["nativeSamples"]==750,"Wrong neutral control")
            rows[spec]={k:r[k] for k in ("item","row","trial","after")}
    require(set(rows)==set(SPECS),"Missing gloves")
    (folder/"table.json").write_text(json.dumps(dict(**metadata,rows=rows),indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    build(parser.parse_args().folder)
