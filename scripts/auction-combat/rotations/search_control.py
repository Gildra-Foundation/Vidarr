"""Private replay of the pinned passive-neck experiment, never a service entry point.

Pass an existing private directory, record|control|trial, then the original
forever_control arguments. Store record_decisions stdout as final-quick first.
"""
import json
from pathlib import Path
import resource
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import forever_control
import gear_core
from combat_batches import Battles
from reference_calibrate import fork_player


def state(player,gear):
    request,actor=fork_player(player.request)
    actor['equipment']=dict(actor['equipment'],items=[v.proto() for v in gear])
    return request,actor


def record(directory,expected):
    original=gear_core.Prepared.__init__

    def prepare(job,*args):
        original(job,*args)
        states=[state(job.player,job._gear(row[4]))[0] for row in expected]
        with (directory/'requests.json').open('x') as out:
            json.dump(states,out,allow_nan=False)
        raise SystemExit(0)

    gear_core.Prepared.__init__=prepare
    try:
        forever_control.main()
    finally:
        gear_core.Prepared.__init__=original


def run(directory,mode):
    started=time.monotonic()
    before=time.process_time()
    decisions=0
    saved=0
    expected=json.loads((directory/'final-quick').read_text().splitlines()[1])
    if len(expected)!=44:
        raise ValueError("This experiment is only for the 44-receipt control")
    if mode=='record':
        return record(directory,expected)
    if mode not in ('control','trial'):
        raise ValueError("Provide record, control or trial")
    states=json.loads((directory/'requests.json').read_text())
    control=gear_core.decide
    measure=Battles.measure
    verified={}

    def decide(*args):
        nonlocal decisions
        actual=control(*args)
        if json.loads(json.dumps([*args,actual]))!=expected[decisions]:
            raise ValueError(('Receipt or sample mismatch',decisions))
        decisions+=1
        return actual

    def check(self,gears,n,encounter=None):
        nonlocal saved
        if n!=750 or encounter is not None:
            return measure(self,gears,n,encounter)
        groups={}
        distinct=[]
        indices=[]
        for gear in gears:
            request,actor=state(self.player,gear)
            if request not in states:
                indices.append((None,len(distinct)))
                distinct.append(gear)
                continue
            neck=actor['equipment']['items'][1]
            if neck==dict(id=12034,randomSuffix=12725):
                neck['id']=12025
            key=json.dumps(request,sort_keys=True)
            if key in verified:
                indices.append((key,None))
                continue
            if key not in groups:
                groups[key]=len(distinct)
                distinct.append(gear)
            indices.append((key,groups[key]))
        saved+=len(gears)-len(distinct)
        rows=measure(self,distinct,n,encounter) if distinct else []
        for key,i in groups.items():
            verified[key]=rows[i]
        return [rows[i] if key is None else verified[key] for key,i in indices]

    gear_core.decide=decide
    if mode=='trial':
        Battles.measure=check
    try:
        forever_control.main()
    finally:
        gear_core.decide=control
        Battles.measure=measure
    if decisions!=len(expected):
        raise ValueError("Missing receipt")
    print(json.dumps(dict(receipts=decisions,saved=saved,wall=time.monotonic()-started,
                          cpu=time.process_time()-before+forever_control.combat_cpu(),
                          peak=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)))


if __name__=="__main__":
    run(Path(sys.argv.pop(1)),sys.argv.pop(1))
