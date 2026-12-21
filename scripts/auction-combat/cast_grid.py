"""Separate training/interval data on public profiles, with actual casts per fight."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from statistics import mean

from triple import RETAIL, training
from retail_response import SPECS, RATINGS, measure
from forever_response import CASES, import_request, demos, perturb
from reference_calibrate import Reference

SEED = 6401139


def grid(bounds):
    lo, hi = bounds[2]
    haste = [round(lo+(hi-lo)*i/8) for i in range(9)]
    return training(bounds), haste


def retail(binary, directory, spec):
    text = (directory/f"MID2_{spec}.simc").read_text()
    points, haste = grid(RETAIL)
    names = (SPECS[spec],*RATINGS)
    scores = []
    for offset in range(0,len(points),12):
        base,*sample = measure(binary,text,names,points[offset:offset+12],100,SEED)
        scores.extend(d-base[0] for d,_ in sample)
    counts = []
    with tempfile.TemporaryDirectory() as work:
        source = Path(work)/"probe.simc"
        report = Path(work)/"report.json"
        for x in haste:
            source.write_text(text+f"\nenchant_haste_rating={x}\n")
            subprocess.run([binary,source,"iterations=100","threads=1","max_time=120","fixed_time=1",
                "vary_combat_length=0","desired_targets=1","fight_style=Patchwerk","deterministic=1",
                "buff_uptime_timeline=0","buff_stack_uptime_timeline=0","report_details=1",f"seed={SEED}",
                f"json={report},version=2,full_states=0"],cwd=work,check=True,stdout=subprocess.DEVNULL,timeout=90)
            actor = json.loads(report.read_bytes())["sim"]["players"][0]
            counts.append((x,{r["name"]:r["num_executes"]["mean"] for r in actor["stats"]
                              if r.get("num_executes",{}).get("mean",0)>0 and r.get("type")=="damage"}))
    return dict(points=points,gains=scores,counts=counts,bounds=RETAIL)


def forever(binary, probe, spec):
    bounds = [(lo,hi) for _,lo,hi in CASES[spec]]
    points, haste = grid(bounds)
    req = import_request(demos()[spec])
    req["simOptions"] = dict(iterations=100,randomSeed=str(SEED),useLabeledRands=True)
    scores, counts = [], []
    with Reference(binary) as engine, Reference(probe) as detail:
        baseline = mean(engine.score(req))
        for delta in points:
            q = req
            for i,x in enumerate(delta,17):
                if x:
                    q = perturb(q,i,x)
            scores.append(mean(engine.score(q))-baseline)
        for x in haste:
            q = perturb(req,19,x) if x else req
            detail.worker.stdin.write(json.dumps(q)+"\n")
            detail.worker.stdin.flush()
            result = json.loads(detail.worker.stdout.readline())
            if result["scores"]!=engine.score(q) or not result["casts"]:
                raise ValueError("Full report changed combat or lacks casts")
            counts.append((x,result["casts"]))
    return dict(points=points,gains=scores,counts=counts,bounds=bounds)


if __name__=="__main__":
    game = sys.argv[1]
    fn, specs = {"retail":(retail,SPECS),"forever":(forever,CASES)}[game]
    binary, aux, output = (Path(s).resolve() for s in sys.argv[2:])
    for spec in specs:
        data = fn(binary,aux,spec)
        with (output/(spec+".json")).open("x") as f:
            json.dump(data,f,allow_nan=False)
        print(spec,len(data["points"]),len(data["counts"]),flush=True)
