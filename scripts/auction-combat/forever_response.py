"""Offline-only held-out test of interaction terms at changing rating efficiency."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
from statistics import mean, stdev
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"forever-auction"))
from combat_batches import CombatPool
from forecast_metrics import evaluate, passes
from market_jobs import demos
from market_search import import_request
from reference_calibrate import perturb
import stat_corners
from stat_corners import Corners
import stat_curves
from stat_curves import Curve

# Match the validated hit ranges and vary crit and haste independently.
CASES = {spec: ((17,lo,hi),(18,0,120),(19,0,120))
         for spec,lo,hi in (("warrior-fury",-20,240),("mage-fire",0,100),("priest-shadow",0,160))}
METHODS = ("original","warped","additive")
SEED = 8194347


def design(axes, mirrored=False):
    # Fixed independent prices for sensitivity to both objectives. No live quotes.
    for j in range(36):
        delta = {i: round(a+(b-a)*(((j*stride+offset)%36)+.5)/36)
                 for (i,a,b),stride,offset in zip(axes,(1,13,23),(0,7,17),strict=True)}
        if mirrored:
            delta = {i:lo+hi-delta[i] if i in (17,19) else delta[i] for i,lo,hi in axes}
        yield delta, 50000 + ((17*j+3)%36)*10000


def predict(model, delta, method):
    origin = model.interpolate({})
    original = model.interpolate(delta)
    if original is None:
        return None
    if method == "original":
        return original-origin
    # Keep one-stat gains unchanged. Modify only the cross terms by mapping
    # each side of the origin to the fraction of response already achieved.
    separate = sum(model.interpolate({i:x})-origin for i,x in delta.items())
    if method == "additive":
        return separate
    if method != "warped":
        raise ValueError(method)
    coords = delta.copy()
    curves = {c.stat:c for c in model.curves}
    for i,lo,hi in model.axes:
        x = delta.get(i,0)
        if not x or i not in curves:
            continue
        c = curves[i]
        end = hi if x > 0 else lo
        gain = c.at(end)
        if abs(gain) > c.radius(end):
            coords[i] = end * max(0.,min(1.,c.at(x)/gain))
        elif c.at(x) == gain == 0:
            coords[i] = 0
    joint = model._surface(coords) - model._surface({})
    return separate + joint - sum(model._local_slopes[i]*coords.get(i,0) for i,_,_ in model.axes)


def collect(pool, spec, axes, mirrored=False):
    req = import_request(demos()[spec])
    req["simOptions"] = dict(iterations=750,randomSeed=str(9168551 if mirrored else SEED),useLabeledRands=True)
    progress = lambda *_: None
    base,_,_ = stat_corners.calibrate(pool,req,axes,spec,None,progress)
    curves,_,_,cost = stat_curves.calibrate(pool,req,axes,spec,None,progress)
    model = base.with_curves(curves)
    control = pool.score(req)
    points = list(design(axes, mirrored))
    requests = []
    for delta,_ in points:
        q = req
        for i,x in delta.items():
            if x:
                q = perturb(q,i,x)
        requests.append(q)
    gains = []
    for sample in pool.score_many(requests):
        diff = [x-y for x,y in zip(sample,control,strict=True)]
        gains.append((mean(diff),stdev(diff)/len(diff)**.5))
    return dict(model=asdict(model),curveFights=cost,points=points,gains=gains)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--mirrored",action="store_true",help="Reflect hit and haste on a second seed")
    args = parser.parse_args()
    reports = {m:{} for m in METHODS}
    with CombatPool(args.binary) as pool:
        for spec, axes in CASES.items():
            data = collect(pool,spec,axes,args.mirrored)
            with (args.output/(spec+".json")).open("x") as f:
                json.dump(data,f,allow_nan=False)
            raw = data["model"]
            model = Corners(raw["axes"],raw["means"],tuple(Curve(**c) for c in raw["curves"]))
            deltas,prices = zip(*data["points"])
            for method in METHODS:
                reports[method][spec] = evaluate([x for x,_ in data["gains"]],
                    [predict(model,d,method) for d in deltas],prices)
            print(json.dumps({spec:{m:r[spec] for m,r in reports.items()}}),flush=True)
    print(json.dumps({m:passes(reports["original"],reports[m]) for m in METHODS[1:]}))


if __name__ == "__main__":
    main()
