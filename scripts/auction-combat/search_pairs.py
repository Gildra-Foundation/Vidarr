"""Audit five alternating prepared Forever controls against one immutable market."""
import json
from pathlib import Path
from statistics import median
import sys
import resource
import time

from paired_combat import summary


def order():
    for index in range(5):
        for side in (index%2,1-index%2):
            yield index+1,side


def compare(cases):
    reference = None
    prepared = [None,None]
    timings = {k:[[],[]] for k in ("prepare","click","total","cpu","peak")}
    for (_,side),(actual,run,usage) in zip(order(),cases,strict=True):
        if actual!=side:
            raise ValueError("Wrong alternation")
        click,prep = run["click"],run["prepare"]
        identity = (run["inputs"],click["result"],click["samples"],click["allFights"],click["series"])
        if reference is not None and reference!=identity:
            raise ValueError("Market, purchases or combat trace changed")
        reference = identity
        if prepared[side] not in (None,prep["fights"]):
            raise ValueError("Unstable calibration work")
        prepared[side] = prep["fights"]
        timings["prepare"][side].append(prep["seconds"])
        timings["click"][side].append(click["totalSeconds"])
        timings["total"][side].append(click["totalSeconds"]+prep["seconds"])
        for field in ("cpu","peak"):
            timings[field][side].append(usage[field])
    _,_,_,fights,series = reference
    if sum(int(size)*count for size,count in series.items())!=fights:
        raise ValueError("Billed fights differ from submitted work")
    measures = {key:summary(*values) for key,values in timings.items()}
    slower = {}
    for key in ("click","total"):
        old,new = timings[key]
        slower[key] = median(new)>1.03*median(old) and sum(b>1.03*a for a,b in zip(old,new))>=4
    return dict(**measures,fights=[n+fights for n in prepared],requestsAfterClick=sum(series.values()),
                regression=any(slower.values()))


def read(directory):
    for index,side in order():
        label = ("before","after")[side]
        report,usage = (directory/f"end-{index}-{label}").read_text().splitlines()
        yield side,json.loads(report),json.loads(usage)


def collect():
    # Invoke this module from the checkout being timed, once per fresh process.
    import forever_control
    sys.argv[1:] = sys.argv[2:]+["--empty-neck","--once","prepare"]
    start = time.process_time()+forever_control.combat_cpu()
    forever_control.main()
    print(json.dumps(dict(cpu=time.process_time()+forever_control.combat_cpu()-start,
                          peak=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)))


if __name__=="__main__":
    if sys.argv[1]=="--collect":
        collect()
    else:
        print(json.dumps(compare(read(Path(sys.argv[1]))),allow_nan=False))
