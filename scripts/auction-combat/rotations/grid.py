"""Record or check ordered public rotation traces. Keep timings out of comparisons."""
import argparse
import gzip
import json
import os
from pathlib import Path
import resource
import sys
import tempfile
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import forever_samples
import simc_samples
from trace_check import trace, compare, grid


def run(binary, profiles, case, controls, capture=True):
    name,seed,targets,n = case
    with tempfile.TemporaryDirectory() as work:
        path = Path(work)/"actions"
        if capture:
            os.environ["GILDRA_ROTATION_TRACE"] = str(path)
        else:
            os.environ.pop("GILDRA_ROTATION_TRACE",None)
        if profiles:
            profile = profiles/f"MID2_{name}.simc"
            metrics, samples, _ = simc_samples.native_run(binary,profile,n,True,True,work,
                                                         seed=seed,targets=targets)
            scores = samples["base"]
        else:
            key = name.lower().replace("_","-")
            req = controls[key]
            encounter = req["encounter"]
            encounter["targets"] = encounter["targets"][:1]*targets
            req["simOptions"] = dict(iterations=n,randomSeed=str(seed),useLabeledRands=True)
            _,(scores,) = forever_samples.measure(binary,[(key,n,json.dumps(req).encode()+b"\n")])
            metrics = [sum(scores)/n,sum(x*x for x in scores)]
        observations = trace(path.read_text().splitlines(),n) if capture else []
        if capture:
            seeds = [s for s,_ in scores] if profiles else list(range(seed,seed+n))
            if [r[0] for r in observations]!=seeds:
                raise ValueError(f"Different RNG seed order at {case}")
        return dict(case=case,events=observations,metrics=metrics,scores=scores)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary",type=Path)
    parser.add_argument("records",type=Path)
    parser.add_argument("--profiles",type=Path)
    parser.add_argument("--record",action="store_true")
    parser.add_argument("--scores-only",action="store_true")
    parser.add_argument("--smoke",action="store_true")
    args = parser.parse_args()
    if args.record and args.scores_only:
        parser.error("Recording requires instrumented engines")
    if args.record:
        args.records.mkdir(parents=True,exist_ok=True)
    with gzip.open(forever_samples.CONTROLS) as f:
        controls=json.load(f)
    start=time.monotonic()
    for case in grid():
        if args.smoke and (case[1]!=3241701 or case[-1]!=32):
            continue
        path=args.records/("-".join(map(str,case))+".json.gz")
        data=run(args.binary,args.profiles,case,controls,not args.scores_only)
        if args.record:
            with gzip.open(path,"xt") as f:
                json.dump(data,f,allow_nan=False)
        else:
            with gzip.open(path) as f:
                previous=json.load(f)
            now=json.loads(json.dumps(data,allow_nan=False))
            if not args.scores_only:
                compare(previous["events"],now["events"])
            if any(previous[key]!=now[key] for key in ("case","scores","metrics")):
                raise ValueError(f"Score or event count changed at {case}")
        print(*case,round(time.monotonic()-start,3),resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
              flush=True)


if __name__=="__main__":
    main()
