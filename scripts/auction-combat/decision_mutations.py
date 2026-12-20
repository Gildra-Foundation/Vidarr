"""Reproduce the offline decision tests against isolated source mutations."""
from pathlib import Path
import sys
import tempfile

from calibration_mutations import change, run

HERE = Path(__file__).resolve().parent
CASES = {
    "shadow_rounds": [
        ("early != full[:n]", "False", "rng_and_length"),
        ("prev = end", "prev = 0", "restart_counts"),
        ("if continuation:", "if True:", "restart_counts"),
        ("gain > 1.96 * error", "gain > 0", "no_lookahead"),
        ("x[0]/x[1]", "x[0]", "equal_and_cheap"),
        ("values = row[:n if paired else n-1]", "values = row[-n:]", "no_lookahead"),
        ("or (high + baseline_width)/cost >= value", "and (high + baseline_width)/cost >= value", "equal_and_cheap"),
        ("if wide:", "if False:", "disagreeing_blocks_widen_shadow_only"),
    ],
    "triple": [
        ("x*y*z", "abs(x*y*z)", "sign_and_knots"),
        ("math.floor(left[k])!=math.floor(right[k])", "left[k]!=right[k]", "cast_changes"),
        ("math.ceil(.9", "math.floor(.9", "interval"),
        ("g+radius>=peak", "False", "generated_coverage"),
        ("(g+radius)/p>=value", "False", "generated_coverage"),
        ("if not math.isfinite(radius)", "if False", "interval"),
        ("if max([0.]+[ratios[i] for i in ids])", "if 0", "generated_coverage"),
        ("s[1]/distance(s)", "abs(s[1])/distance(s)", "local_zero_and_sign"),
        ("rng.shuffle(col)", "col.reverse()", "design"),
    ],
    "search_pairs": [
        ("if actual!=side:", "if False:", "incomplete_or_reordered"),
        ("reference!=identity", "False", "reject_drift"),
        ("if prepared[side] not in (None,prep[\"fights\"]):", "if False:", "reject_drift"),
        ("regression=any(slower.values())", "regression=False", "slow_but_correct"),
    ],
}


def main():
    for name,cases in CASES.items():
        args = [sys.executable,"-B","-m","unittest","test_"+name]
        run(HERE,args)
        with tempfile.TemporaryDirectory() as work:
            for old,new,test in cases:
                change(HERE/(name+".py"),old,new,Path(work))
                run(work,args,"FAIL: test_"+test,PYTHONPATH=str(HERE))
                print("detected",name,test,flush=True)


if __name__=="__main__":
    main()
