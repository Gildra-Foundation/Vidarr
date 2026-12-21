"""Independent WoWSims hit-rating controls for local, endpoint and curved forecasts."""
import argparse
import json
from pathlib import Path
import statistics

from combat_batches import CombatPool
from market_jobs import demos
from market_search import import_request
from reference_calibrate import perturb
import stat_corners

# Points for scoring exclude training endpoints and midpoints.
CASES = (("mage-fire",0,100),("warrior-fury",-20,240),("priest-shadow",0,160))
SEEDS = (4328209,7102381,1597471,3829283)


def verify(pool, name, low, high, original):
    q = import_request(demos()[name])
    q["simOptions"] = dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
    endpoints = ((17,low,high),)
    model,_,_ = stat_corners.calibrate(pool,q,endpoints,name,None,lambda *a:None)
    reference = model
    if not original:
        from stat_curves import calibrate
        curves,_,_,_ = calibrate(pool,q,endpoints,name,None,lambda *a:None)
        model = model.with_curves(curves)
    checks = [int(low+(high-low)*p/100) for p in (7,19,33,43,57,69,81,93)]
    points = sorted(set([*checks,low,high,0,(low+high)//2]))
    assert not set(checks).intersection(x for c in model.curves for x,_ in c.knots)
    old_errors = []
    errors = []
    results = []
    for seed in SEEDS:
        trial = dict(q,simOptions=dict(q["simOptions"],randomSeed=str(seed)))
        fights = dict(zip(points,pool.score_many([perturb(trial,17,x) if x else trial for x in points]),strict=True))
        gain = {x:statistics.mean(v)-statistics.mean(fights[0]) for x,v in fights.items()}
        pred = {x:model.interpolate({17:x})-model.interpolate({}) for x in points}
        if name=="mage-fire":
            assert fights[50]==fights[100]
            if not original:
                assert abs(pred[100]-pred[50])<1e-8
        old_errors.extend(abs(reference.interpolate({17:x})-reference.interpolate({})-gain[x]) for x in checks)
        errors.extend(abs(pred[x]-gain[x]) for x in checks)
        results.append(dict(seed=seed,observed=gain,predicted=pred))
    if not original:
        assert statistics.mean(errors)<statistics.mean(old_errors)
    return dict(profile=name,mae=statistics.mean(errors),endpointMAE=statistics.mean(old_errors),results=results)


if __name__=="__main__":
    cmd = argparse.ArgumentParser(description=__doc__)
    cmd.add_argument("binary",type=Path)
    cmd.add_argument("--original",action="store_true")
    args = cmd.parse_args()
    with CombatPool(args.binary) as engine:
        for case in CASES:
            print(json.dumps(verify(engine,*case,args.original)),flush=True)
