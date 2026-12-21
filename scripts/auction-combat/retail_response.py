"""Offline level-90 MID2 controls for signed probes and diminishing returns."""
import argparse
from itertools import combinations
import json
from pathlib import Path
import re
import sys
import tempfile

import simc_samples
from forecast_metrics import evaluate, passes
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"forever-auction"))
import gear_core

SPECS = {"Warrior_Fury":"strength","Mage_Fire":"intellect","Priest_Shadow":"intellect"}
RATINGS = ("crit_rating","haste_rating","mastery_rating","versatility_rating")
PAIRS = tuple(combinations(range(1,5),2))
STEP = 150
# SimC 18428cd, DBC level 90, damage done. See player_t::apply_combat_rating_dr.
SCALE = (None,46,44,46,54)
KNOTS = ((0,0),(30,30),(40,39),(50,47),(60,54),(80,66),(100,76),(200,126))


def effective(amount, scale):
    if not scale:
        return amount
    value = max(0,amount/scale)
    for (x,a),(y,b) in zip(KNOTS,KNOTS[1:]):
        if value <= y:
            return scale*(a+(b-a)*(value-x)/(y-x))
    raise ValueError("Outside calibrated DBC range")


def design(mirrored=False):
    for j in range(36):
        delta = tuple(round(lo+(hi-lo)*(((j*stride+offset)%36)+.5)/36)
                      for lo,hi,stride,offset in ((-75,75,7,9),(-150,240,13,1),(-320,320,1,0),
                                                  (-250,250,23,17),(-100,150,11,4)))
        if mirrored:
            delta = tuple(-x if i in (0,2,3) else x for i,x in enumerate(delta))
        yield delta, 50000+((17*j+3)%36)*10000


def probes():
    for i in range(5):
        for v in (-STEP,STEP):
            yield tuple(v if i==j else 0 for j in range(5))
    for a,b in PAIRS:
        yield tuple(STEP if j in (a,b) else 0 for j in range(5))


def response(origin, delta, slopes, residuals, method):
    if method in ("original","rust","rust_curve"):
        # Identical primary stat in the sentinel row plus the signed delta.
        row = [0,0,0,origin[0],*([0]*15),origin[0]+delta[0],*([0]*15)]
        config = [1e6,STEP,0,1,*delta[1:],*slopes,*residuals]
        if method=="rust_curve":
            config[18:] = [0]*len(residuals)
        if method!="original":
            config.extend(origin[1:])
        return gear_core._numbers(14,row,config,1)[0]-1e6
    if method not in ("curve","linear","signed"):
        raise ValueError(method)
    gain = 0.
    coords = [0.]*5
    for j,x in enumerate(delta):
        step = STEP if x>=0 else -STEP
        scale = SCALE[j] if method!="linear" else None
        a = effective(origin[j],scale)
        span = effective(origin[j]+step,scale)-a
        if span:
            fraction = (effective(origin[j]+x,scale)-a)/span
            gain += slopes[2*j+int(x>=0)]*step*fraction
            coords[j] = min(1.,fraction)*(1 if x >= 0 else -1)
    if method=="signed":
        gain += sum(r*coords[i]*coords[j] for (i,j),r in zip(PAIRS,residuals,strict=True))
    return gain


def measure(binary, profile, names, points, count, seed, origin=None):
    with tempfile.TemporaryDirectory() as work:
        source = Path(work)/"control.simc"
        with source.open("w") as f:
            print(profile,file=f)
            for i,delta in enumerate(points):
                for name,x in zip(names,delta,strict=True):
                    if x:
                        print(f'profileset."p{i}"+=enchant_{name}={x}',file=f)
        metrics,_,_ = simc_samples.native_run(binary,source,count,False,True,work,seed=seed)
        if origin is not None:
            actor = json.loads((Path(work)/"result.json").read_bytes())["sim"]["players"][0]
            stats = actor["collected_data"]["buffed_stats"]["stats"]
            origin[1:] = [stats[k] for k in RATINGS]
        rev,scores,_ = metrics
        if rev!="18428cd" or len(scores)!=len(points)+1:
            raise ValueError("Different DBC or missing control")
        return [scores["base"]]+[scores[f"p{i}"] for i in range(len(points))]


def collect(binary, directory, spec, mirrored=False):
    text = (directory/f"MID2_{spec}.simc").read_text()
    if "\nlevel=90\n" not in text:
        raise ValueError("Need a level 90 MID2 profile")
    names = (SPECS[spec],*RATINGS)
    origin = [int(re.search(rf"^# gear_{name}=(\d+)$",text,re.M)[1]) for name in names]
    calibration = measure(binary,text,names,list(probes()),100,3241701,origin)
    points,prices = zip(*design(mirrored))
    truth = measure(binary,text,names,points,750,9168551 if mirrored else 8194347)
    return dict(origin=origin,probes=calibration,truth=truth,points=points,prices=prices)


def check(data):
    base,*scores = [x for x,se in data["probes"]]
    slopes = [(x-base)/(STEP if i%2 else -STEP) for i,x in enumerate(scores[:10])]
    residuals = [x-scores[2*i+1]-scores[2*j+1]+base for x,(i,j) in zip(scores[10:],PAIRS,strict=True)]
    truth = data["truth"]
    observed = [x-truth[0][0] for x,se in truth[1:]]
    for d in data["points"]:
        for native,model in (("rust","signed"),("rust_curve","curve")):
            actual = response(data["origin"],d,slopes,residuals,native)
            expected = response(data["origin"],d,slopes,residuals,model)
            if abs(actual-expected)>1e-7:
                raise ValueError(f"Native {model} response diverged by {actual-expected}")
    return {method:evaluate(observed,[response(data["origin"],d,slopes,residuals,method)
                                     for d in data["points"]],data["prices"])
            for method in ("original","linear","curve","signed")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary",type=Path)
    parser.add_argument("profiles",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--mirrored",action="store_true",help="Reverse primary, haste and mastery deltas on an independent seed")
    args = parser.parse_args()
    gear_core.require_library()
    reports = {}
    for spec in SPECS:
        data = collect(args.binary,args.profiles,spec,args.mirrored)
        with (args.output/(spec+".json")).open("x") as f:
            json.dump(data,f,allow_nan=False)
        metrics = check(data)
        print(json.dumps({spec:metrics}),flush=True)
        for method,row in metrics.items():
            reports.setdefault(method,{})[spec] = row
    reports["selected"] = {spec:reports["curve" if spec=="Warrior_Fury" else "signed"][spec] for spec in SPECS}
    print(json.dumps({m:passes(reports["original"],reports[m]) for m in ("linear","curve","signed","selected")}))
    if not passes(reports["original"],reports["selected"]):
        raise SystemExit("Selected estimator regressed")


if __name__=="__main__":
    main()
