"""Resample Retail tank recommendations and their prior alternatives on fixed SimC seeds."""
import argparse
import hashlib
import json
import math
from pathlib import Path
from statistics import mean

from gear_tank_alternatives import compare
from verify_tank_alternatives import measure, require, REV

SEEDS = (31459, 739391, 2471101, 3241701, 5187329)
CHOICES = (251135, 251153)


def summarize(rows, kind="mixed"):
    results = []
    for spec in (268,581):
        group = [r for r in rows if r["spec"]==spec]
        require(tuple(r["seed"] for r in group)==SEEDS,"Missing seeds")
        require(len({r["base"]["dtps"] for r in group})==len(SEEDS),"Identical streams")
        for item in (CHOICES if kind=="mixed" else (*CHOICES,159327)):
            samples = [r["tests"][str(item)] for r in group]
            baseline = [r["base"] for r in group]
            def pooled(series):
                require(all(s["samples"]==749 and s["profile"]==kind and (kind!="mixed" or
                            all(s["sources"][k]["executions"]>0 for k in ("spell_nuke","melee_main_hand")))
                            for s in series),"Incomplete mixed trial")
                return dict(dtps=mean(s["dtps"] for s in series), deaths=sum(s["deaths"] for s in series),
                            dtpsStandardError=math.sqrt(sum(s["dtpsStandardError"]**2 for s in series))/len(series))
            before, after = pooled(baseline), pooled(samples)
            results.append(dict(spec=spec,item=item,delta=after["dtps"]-before["dtps"],
                                margin=1.96*(after["dtpsStandardError"]+before["dtpsStandardError"]),
                                verdict=compare(before,after),
                                individual=[compare(b,a) for b,a in zip(baseline,samples,strict=True)]))
    return results


def run(engine,inputs,out,kind="mixed"):
    with engine.open("rb") as f:
        sha = hashlib.file_digest(f,"sha256").hexdigest()
    require(sha=="969645547806ef7b24d28b339eeaa2d17e3aa2c03972f3da5d28d53676b9304f","Different binary")
    rows = []
    for spec in (268,581):
        snapshot = json.loads((inputs/f"base{spec}-input.json").read_bytes())
        armory = snapshot["armory"]
        require(armory["activeSpecializationId"]==spec and snapshot["full"],"Wrong profile")
        choices = {r["target"]["itemId"]:r["target"] for r in snapshot["options"]}
        for seed in SEEDS:
            base = measure(engine,armory,kind,None,seed=seed)
            tests = {str(i):measure(engine,armory,kind,choices[i],seed=seed) for i in (CHOICES if kind=="mixed" else (*CHOICES,159327))}
            rows.append(dict(spec=spec,seed=seed,base=base,tests=tests))
            print(spec,seed,[compare(base,t) for t in tests.values()],flush=True)
    out.write_text(json.dumps(dict(engine=REV,binary=sha,rows=rows,results=summarize(rows,kind)),indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("engine","inputs","out"):
        parser.add_argument(key,type=Path)
    parser.add_argument("--kind", choices=("mixed","melee","magic"),default="mixed")
    run(**vars(parser.parse_args()))
