"""Negative control. Requires both test-only patches in order (capture, resume)."""
import argparse
import json
from pathlib import Path
import tempfile

from simc_samples import native_run


def evaluate(exe, profile, start, end, seed):
    with tempfile.TemporaryDirectory() as work:
        def run(count, mode=None):
            return native_run(exe, profile, count, True, False, work, experiment=mode,
                              seed=seed, skip=start-1 if mode=="LOAD" else 0)
        control, full, _ = run(end)
        _, early, _ = run(start,"SAVE")
        resumed, suffix, _ = run(end,"LOAD")
    if control[0]!=resumed[0] or full.keys()!=early.keys() or full.keys()!=suffix.keys():
        raise ValueError("Build or actor changed")
    for actor, rows in full.items():
        tail = suffix[actor]
        if rows[:start]!=early[actor] or rows[0]!=tail[0] or rows[start][0]!=tail[1][0]:
            raise ValueError("Different prefix, warmup or seed at restart")
        mismatch = next((i for i,(a,b) in enumerate(zip(rows[start:],tail[1:],strict=True),start) if a!=b),None)
        mean,error = control[1][actor]
        new_mean,new_error = resumed[1][actor]
        yield dict(start=start, end=end, seed=seed, actor=actor, firstMismatch=mismatch,
                   meanDelta=new_mean-mean, errorDelta=new_error-error, avoided=start-1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary",type=Path)
    parser.add_argument("profiles",type=Path,nargs="+")
    parser.add_argument("--quick-only",action="store_true")
    args = parser.parse_args()
    mismatch = False
    for i, profile in enumerate(args.profiles):
        for start,end,seed in [(16,32,None),(16,32,816227),(32,100,None),(32,100,816227),(100,750,None)]:
            if args.quick_only and end==750:
                continue
            for row in evaluate(args.binary,profile,start,end,seed):
                mismatch |= row["firstMismatch"] is not None or row["meanDelta"]!=0 or row["errorDelta"]!=0
                print(json.dumps(dict(profile=i,**row),allow_nan=False),flush=True)
    if mismatch:
        raise SystemExit("Unsafe continuation: ordered fights, mean or standard error changed")


if __name__=="__main__":
    main()
