"""Measure engine child resource use in a fresh parent for each profile grid."""
import hashlib
import json
import os
from pathlib import Path
import resource
import subprocess
import sys

import forever_samples
from paired_combat import forever_cases, retail, summary


def sample(binary, profiles):
    if profiles:
        if len(profiles)!=2:
            raise ValueError("Provide Fury and Fire")
        capture = os.environ.get("GILDRA_UNINSTRUMENTED")!="1"
        seconds, result = retail(binary, dict(zip(("warrior-fury","mage-fire"),profiles)),True,capture)
    else:
        seconds, result = forever_samples.measure(binary,list(forever_cases()))
    signature = hashlib.sha256(json.dumps(result,sort_keys=True,allow_nan=False).encode()).hexdigest()
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return dict(seconds=seconds,cpu=usage.ru_utime+usage.ru_stime,peakKiB=usage.ru_maxrss,
                calls=12,fights=1200,signature=signature)


def pairs(binaries,profiles):
    first = None
    clocks = [[] for _ in binaries]
    for pair in range(5):
        for side in (pair%2,1-pair%2):
            out = subprocess.check_output([sys.executable,__file__,"--one",binaries[side],*profiles])
            row = json.loads(out)
            if first is None:
                first = row["signature"]
            if row["signature"]!=first:
                raise ValueError(f"Trace mismatch pair {pair} side {side}")
            clocks[side].append(row["seconds"])
            print(json.dumps(dict(pair=pair,side=side,**row)),flush=True)
    print(json.dumps(summary(*clocks)))


if __name__=="__main__":
    if sys.argv[1]=="--one":
        print(json.dumps(sample(Path(sys.argv[2]),list(map(Path,sys.argv[3:])))))
    else:
        pairs(sys.argv[1:3],sys.argv[3:])
