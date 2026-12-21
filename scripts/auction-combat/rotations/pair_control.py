"""Private offline replay of already audited passive neck controls only."""
import json
from pathlib import Path
import resource
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import forever_samples
from finalists import group


def prepare(requests, records):
    work,keys=[],[]
    for request,row in zip(requests,records,strict=True):
        actor=request['raid']['parties'][0]['players'][0]
        if 'dpsWarrior' not in actor or 'itemSwap' in actor:
            raise ValueError("Unexpected control")
        neck=actor['equipment']['items'][1]
        sim=request['simOptions']
        if sim!=dict(iterations=750,randomSeed='3241701',useLabeledRands=True):
            raise ValueError("Unexpected settings")
        sim.update(iterations=650,randomSeed='3241801')
        body=json.dumps(request).encode()+b'\n'
        # The pair is an offline fixture for neck_test.go.txt only.
        if neck==dict(id=12034,randomSuffix=12725):
            neck['id']=12025
        keys.append(json.dumps(request,sort_keys=True).encode())
        work.append(('warrior-fury',650,body,row[1][100:]))
    _,indices=group(keys)
    members=[i for i,j in enumerate(indices) if indices.count(j)>1]
    if len(members)!=8:
        raise ValueError("Different market")
    return [work[i] for i in members],[keys[i] for i in members]


def measure(binary,work,keys,share):
    before=resource.getrusage(resource.RUSAGE_CHILDREN)
    start=time.monotonic()
    if share:
        unique,indices=group(keys)
        rows=[work[keys.index(k)][:3] for k in unique]
    else:
        indices=list(range(len(work)))
        rows=[r[:3] for r in work]
    _,scores=forever_samples.measure(binary,rows)
    if [scores[i] for i in indices]!=[r[3] for r in work]:
        raise ValueError("Different per-fight damage")
    usage=resource.getrusage(resource.RUSAGE_CHILDREN)
    return dict(seconds=time.monotonic()-start,peakKiB=usage.ru_maxrss,
                cpu=usage.ru_utime+usage.ru_stime-before.ru_utime-before.ru_stime,
                fights=650*len(rows),calls=len(rows),side=share)


if __name__=="__main__":
    binary,requests,records=map(Path,sys.argv[1:])
    work,keys=prepare(json.loads(requests.read_text()),json.loads(records.read_text().splitlines()[1]))
    for i in range(5):
        for side in (i%2,1-i%2):
            print(json.dumps(measure(binary,work,keys,side)),flush=True)
