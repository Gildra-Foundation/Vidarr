"""Measure the last-three-fights proof on a private native decision ledger."""
import json
from pathlib import Path
import resource
import sys
import time

from finalists import paired_loss


def trial(rows,enabled):
    cpu=time.process_time()
    start=time.perf_counter()
    kept=[]
    saved=0
    for i,(base,scores,_,cost,gear,_,_,answer) in enumerate(rows):
        if len(gear)!=17 or len(scores)!=750 or len(base)!=750 or cost<0:
            raise ValueError("Invalid control")
        if enabled and paired_loss(base,scores[:747]):
            if answer is not None:
                raise ValueError(f"A leader update was skipped at {i}")
            saved+=3
        elif answer is not None:
            kept.append((i,answer))
    return kept,dict(side=enabled,wall=time.perf_counter()-start,cpu=time.process_time()-cpu,
                      saved=saved,finalists=len(rows),rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


if __name__=="__main__":
    report,ledger=map(json.loads,Path(sys.argv[1]).read_text().splitlines())
    if not ledger or report["cold"]["scored"]!=len(ledger)+1:
        raise ValueError("Different receipt count")
    reference=trial(ledger,False)[0]
    for pair in range(5):
        for side in (pair%2,1-pair%2):
            updates,info=trial(ledger,side)
            if updates!=reference:
                raise ValueError("Different leaders")
            print(json.dumps(info))
