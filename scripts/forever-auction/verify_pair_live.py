"""Replay the complete two-zone comparison on DEV and retain public fields only."""
import argparse
import json
from pathlib import Path
from pair_release import REVISION
from verify_dev_gear import FIELDS, check, require, run
from verify_isolated_rankings import SPECS, ZONES, body


def capture(folder, revision):
    out = folder/"live"
    out.mkdir(exist_ok=True)
    for spec in SPECS:
        for zone in ZONES:
            name = spec+"-"+zone+".json"
            ref = json.loads((folder/"rank"/name).read_bytes())
            job = run(body((spec,zone)))
            data = {k:job[k] for k in FIELDS+("visited","domainSize","effectRevision") if k in job}
            (out/name).write_text(json.dumps(dict(data,foreignGuestHTTP=404),indent=2)+"\n")
            require(job["revision"]==revision and job["effectRevision"]==REVISION,"Wrong release")
            best = job["bestDps"]
            check(best,job)
            winner = ref["ranks"]["isolated"][0]
            direct = next(r["isolated"] for r in ref["rows"] if r["id"]==winner)
            require(job["domainExhausted"] and job["visited"]==int(job["domainSize"])
                    and job["scored"]==len(ref["rows"])+1
                    and job["simulationFights"]==750*job["scored"],"Incomplete search")
            require(len(best["changes"])==1 and best["changes"][0]["item"]["id"]==winner
                    and abs(best["dps"]-direct["dps"])<1e-7
                    and abs(job["baselineDps"]-ref["baseline"])<1e-7,"Unexpected recommendation")
            print(spec,zone,winner,best["gain"],flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("revision")
    capture(**vars(parser.parse_args()))
