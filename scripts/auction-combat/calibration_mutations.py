"""Check that high-impact regressions fail their intended assertions in isolation."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
FOREVER = ROOT/"scripts"/"forever-auction"
GO = ROOT/"backend"
ENGINE = GO/"internal"/"rotationlab"


def run(cwd, args, expected=None, **extra):
    result = subprocess.run(args,cwd=cwd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                            env=dict(os.environ,**extra),text=True,timeout=150)
    if expected is None:
        if result.returncode:
            raise RuntimeError(result.stdout[-1000:])
    elif (result.returncode==0 or expected not in result.stdout or
          "build failed" in result.stdout or "AssertionError" not in result.stdout and "--- FAIL:" not in result.stdout):
        raise AssertionError(f"Mutant did not reach {expected}\n{result.stdout[-1000:]}")


def change(path, old, new, temp):
    source = path.read_text()
    if source.count(old)!=1:
        raise ValueError(f"Review mutation for {path.name}")
    destination = temp/path.name
    destination.write_text(source.replace(old,new))
    return destination


def test_forever(temp):
    args = [sys.executable,"-B","-m","unittest","test_precalibration"]
    env = dict(PYTHONPATH=str(FOREVER))
    run(temp,args,**env)
    for old,new,test in (
        ("fields=fields,seeds=seeds","fields=(),seeds=seeds","test_identity_follows_actual_probes"),
        ("dict(request,simOptions=options)","dict(simOptions=options)","test_prepared_matches_cold_and_scope"),
        ("self.current[\"owner\"]==owner","True","test_loss_of_interest_and_deduplication"),
        ("self.cache.get_fights(self.keys)","{}","test_partial_never_ranked_and_replays_completed_windows"),
        ("not all(map(math.isfinite,row))","False","test_bad_output_not_saved"),
    ):
        change(FOREVER/"precalibration.py",old,new,temp)
        run(temp,args,"FAIL: "+test,**env)
        print("detected",old,flush=True)


def test_retail(temp):
    args = ["./internal/rotationlab","-count=1","-run","^(TestAuctionWarmScope|TestForegroundInterruptsIdleCalibration|TestAuctionBinaryScope)$"]
    run(GO,["go","test",*args])
    for name,old,new,test in (
        ("auction_warmup.go","[]any{owner, e.auctionBinary, input}","[]any{e.auctionBinary, input}","TestAuctionWarmScope"),
        ("auction_warmup.go","[]any{owner, e.auctionBinary, input}","[]any{owner, e.auctionBinary}","TestAuctionWarmScope"),
        ("auction_warmup.go","time.Now().Before(w.expires)","true","TestAuctionWarmScope"),
        ("engine_admission.go","w.cancel()","_ = w.cancel","TestForegroundInterruptsIdleCalibration"),
        ("simc.go","input.marketCombat && isAuctionMeasurement(input)","isAuctionMeasurement(input)","TestAuctionBinaryScope"),
    ):
        filename = ENGINE/name
        overlay = temp/"overlay.json"
        overlay.write_text(json.dumps({"Replace":{str(filename):str(change(filename,old,new,temp))}}))
        run(GO,["go","test",f"-overlay={overlay}",*args],"--- FAIL: "+test+" ")
        print("detected",old,flush=True)


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as work:
        test_forever(Path(work))
        test_retail(Path(work))
