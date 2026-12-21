"""Evaluate two residual corrections without giving them access to held-out combat."""
from pathlib import Path
import json
import random
import resource
import sys
import time

from forecast_metrics import evaluate, passes
from forever_response import CASES, Corners, Curve, predict
from retail_response import SPECS, STEP, PAIRS, response
from triple import calibrate, decide, fit, threshold, replay_losses


def reference(spec, data):
    if spec in CASES:
        raw = data["model"]
        model = Corners(raw["axes"],raw["means"],tuple(Curve(**c) for c in raw["curves"]))
        points = [tuple(row[str(i)] for i in range(17,20)) for row,_ in data["points"]]
        prices = [p for _,p in data["points"]]
        gains = [d for d,_ in data["gains"]]
        def forecast(row):
            return predict(model,dict(enumerate(row,17)),"original")
    else:
        points = list(map(tuple,data["points"]))
        prices = data["prices"]
        base,*sample = [x for x,se in data["truth"]]
        gains = [x-base for x in sample]
        base,*sample = [x for x,se in data["probes"]]
        slopes = [(x-base)/(STEP if i%2 else -STEP) for i,x in enumerate(sample[:10])]
        residuals = [x-sample[2*i+1]-sample[2*j+1]+base for x,(i,j) in zip(sample[10:],PAIRS,strict=True)]
        def forecast(row):
            return response(data["origin"],row,slopes,residuals,"curve" if spec=="Warrior_Fury" else "signed")
    return forecast,points,prices,gains


def trial(spec, training, data, method):
    forecast,points,prices,gains = reference(spec,data)
    result = [forecast(row) for row in points]
    if method=="base":
        return result, None, []
    rows = training["points"]
    if set(map(tuple,rows)).intersection(points) or len(set(points))!=36:
        raise ValueError("Overlapping train/test")
    scale = [max(abs(lo),abs(hi)) for lo,hi in training["bounds"]]
    def norm(row):
        return tuple(v/s for v,s in zip(row,scale,strict=True))
    counts = training["counts"]
    if spec in CASES:
        counts = [(x,{k:v for k,v in c.items() if k.startswith("spell_id:")}) for x,c in counts]
    knots = threshold(counts)
    residual = [y-forecast(row) for y,row in zip(training["gains"],rows,strict=True)]
    x = list(map(norm,rows))
    correction = fit(x[:36],residual[:36],[k/scale[2] for k in knots],2,method)
    radius = calibrate([abs(y-correction(row)) for y,row in zip(residual[36:],x[36:],strict=True)])
    return [v+correction(norm(row)) for v,row in zip(result,points,strict=True)],radius,knots


def measure(spec,training,data,method):
    cpu = time.process_time()
    start = time.perf_counter()
    predicted,radius,knots = trial(spec,training,data,method)
    seconds = time.perf_counter()-start
    cpu = time.process_time()-cpu
    _,_,prices,gains = reference(spec,data)
    metrics = evaluate(gains,predicted,prices)
    if radius is not None:
        ids = decide(predicted,prices,radius)
        missed = replay_losses(gains,prices,ids)
        shuffled = prices.copy()
        rng = random.Random(367130)
        stress = 0
        for _ in range(100):
            rng.shuffle(shuffled)
            keep = decide(predicted,shuffled,radius)
            stress += bool(replay_losses(gains,shuffled,keep))
        metrics.update(knots=knots,radius=radius,kept=len(ids),lostAfterReplay=missed,shuffledLosses=stress,
                       covered=sum(abs(x-y)<=radius for x,y in zip(gains,predicted,strict=True)))
    metrics["wrongSign"] = sum((x>0)!=(y>0) for x,y in zip(gains,predicted,strict=True))
    return seconds,cpu,metrics


def main(training,one,two):
    def read(directory,spec):
        return json.loads((directory/(spec+".json")).read_text())
    for method in ("triple","local"):
        for game,specs in (("forever",CASES),("retail",SPECS)):
            inputs = [(spec,seed,read(training,spec),read(folder,spec)) for spec in specs
                      for seed,folder in enumerate((one,two))]
            times = {key:[] for key in ("base",method)}
            reports = {}
            for pair in range(5):
                for key in (("base",method) if pair%2==0 else (method,"base")):
                    measured = [(f"{spec}-{seed}",measure(spec,cal,data,key)) for spec,seed,cal,data in inputs]
                    rows = {k:r for k,(_,_,r) in measured}
                    if reports.setdefault(key,rows)!=rows:
                        raise ValueError("Non-deterministic forecast")
                    times[key].append([sum(r[i] for _,r in measured)*1000 for i in (0,1)])
            print(json.dumps(dict(game=game,method=method,ms=times,metrics=reports,
                passed=passes(reports["base"],reports[method]),
                peakKiB=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss),allow_nan=False),flush=True)


if __name__=="__main__":
    main(*map(Path,sys.argv[1:]))
