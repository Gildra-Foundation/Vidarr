"""Instrumented SimC runs for paid Retail probes, outside live selection."""
import json
import math
from pathlib import Path
import resource
import sys
import tempfile
from statistics import mean, pstdev

from shadow_rounds import leaders, screen, verify
from simc_samples import native_run

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "forever-auction"))
import gear_core


def main(binary, profile, price_file):
    prices = json.loads(price_file.read_text())
    seed = 3241701

    def run(n):
        with tempfile.TemporaryDirectory() as work:
            return native_run(binary,profile,n,True,True,work,seed=seed)

    reference, full, timing = run(750)
    names = list(prices)
    if set(full) != {"base", *names} or any(x<=0 for x in prices.values()):
        raise ValueError("Provide the complete, positive price table")
    costs = list(prices.values())
    values = {k:[v for _,v in series[1:]] for k,series in full.items()}
    for k,row in values.items():
        moments = (mean(row), pstdev(row)/math.sqrt(len(row)))
        if not all(math.isclose(a,b,rel_tol=1e-10) for a,b in zip(moments,reference[1][k],strict=True)):
            raise ValueError("Warmup or standard error mismatch")
    base = values["base"]
    def answer(ids):
        result = leaders(base,[values[names[i]] for i in ids],[costs[i] for i in ids],False)
        return [ids[i] if i is not None else None for i in result]

    print(json.dumps(dict(full=answer(list(range(len(names)))),fights=750*len(full),timing=timing)),flush=True)
    stats, control, t = run(100)
    for k, series in control.items():
        verify(series,full[k],100)
    print(json.dumps(dict(standard100=t,fights=100*len(full))),flush=True)
    config = [*stats[1]["base"],100]*2
    for pair in range(5):
        modes = ["standard","early","wide"]
        for mode in modes[::-1] if pair%2 else modes:
            ids = list(range(len(names)))
            rounds = {"standard":[32],"early":[16,32],"wide":[16]}[mode]
            wall = cpu = 0.
            for n in rounds:
                metrics, samples, timing = run(n)
                for k, series in samples.items():
                    verify(series, full[k], n)
                wall += timing[0]
                cpu += timing[1]
                fields = [x for i in ids for x in (*metrics[1][names[i]],n,costs[i])]
                exact = list(map(int,gear_core._numbers(19,fields,config,len(ids))))
                rows = [values[names[i]] for i in ids]
                amounts = [costs[i] for i in ids]
                if exact != screen(base[:99],rows,amounts,n,False):
                    raise ValueError("Rust screen mismatch")
                if mode == "wide":
                    exact = screen(base[:99],rows,amounts,n,False,True)
                ids = [ids[i] for i in exact]
            print(json.dumps(dict(pair=pair,mode=mode,seconds=wall,cpu=cpu,
                  peakKiB=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
                  calls=len(rounds),fights=sum(rounds)*len(full),kept=len(ids),leaders=answer(ids))),flush=True)


if __name__ == "__main__":
    main(*map(Path,sys.argv[1:]))
