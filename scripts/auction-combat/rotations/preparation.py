"""Measure build-specific SimC initialization on five pairs per specialization."""
from pathlib import Path
import statistics
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import simc_samples


def preparation(control,trial,profiles):
    before,after=[],[]
    for name in ("Warrior_Fury","Mage_Fire","Priest_Shadow"):
        profile=profiles/f"MID2_{name}.simc"
        expected=None
        for i in range(5):
            for side in (i%2,1-i%2):
                with tempfile.TemporaryDirectory() as work:
                    metrics,_,times=simc_samples.native_run((control,trial)[side],profile,32,
                                                           False,True,work,seed=3241701)
                    if expected is not None and metrics!=expected:
                        raise ValueError(f"Different combat result for {name}")
                    expected=metrics
                    (before,after)[side].append(times[2])
    return [[round(x*1000,3) for x in (min(v),statistics.median(v),max(v))] for v in (before,after)]


if __name__=="__main__":
    print(preparation(*map(Path,sys.argv[1:])))
