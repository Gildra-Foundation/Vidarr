"""Run inside an isolated disposable release with a private FOREVER_STATE."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import subprocess
import sys
from contextlib import contextmanager
import time

from market_jobs import Jobs, demos, validate
from variants import MarketCatalog


@contextmanager
def worker():
    # Keep the temporary database alive until the supervisor has stopped.
    command = ("from market_jobs import Jobs,supervise; import os; from pathlib import Path; "
               "supervise(Jobs(os.environ['FOREVER_STATE'],Path('REVISION').read_text().strip()))")
    with subprocess.Popen([sys.executable,"-c",command]) as process:
        try:
            yield
        finally:
            process.terminate()


def main():
    revision=Path("REVISION").read_text().strip()
    catalog=MarketCatalog.load(Path(os.environ["FOREVER_DATABASE"]))
    profiles=list(demos().items())
    with tempfile.TemporaryDirectory() as state:
        os.environ["FOREVER_STATE"]=state
        jobs=Jobs(state,revision)
        jobs.initialize()

        def run(i):
            name,profile=profiles[i%len(profiles)]
            profile=deepcopy(profile)
            slots=[5] if i<9 else [9] if i<18 else [5,9]
            for slot in slots:
                profile["raid"]["parties"][0]["players"][0]["equipment"]["items"][slot]={}
            owner=f"test-{batch}-{i}"
            base=dict(profile=profile,source="loot",locations=["onyxias-lair"],slots=slots)
            bodies={mode:validate(dict(base,mode=mode),catalog,{}) for mode in ("quick","full")}
            start=time.monotonic()
            def search(mode):
                body=bodies[mode]
                while True:
                    try:
                        job=jobs.add(owner,body)
                        break
                    except OverflowError as e:
                        if str(e)!="Search queue is full" or time.monotonic()-start>420:
                            raise
                        time.sleep(.25)
                assert jobs.get(job,"other") is None
                while time.monotonic()-start<480:
                    row=jobs.get(job,owner)
                    if row["state"] not in ("queued","running"):
                        assert row["state"]=="done", (name,row.get("reason"))
                        return row
                    time.sleep(.1)
                raise TimeoutError(name)
            quick=search("quick")
            elapsed=time.monotonic()-start
            full=search("full")
            assert full["domainExhausted"]
            gap=100*(full["bestDps"]["dps"]-quick["bestDps"]["dps"])/full["bestDps"]["dps"]
            again=time.monotonic()
            repeat=search("quick")
            assert repeat.get("resultReused") and repeat["bestDps"]==quick["bestDps"]
            latency=time.monotonic()-again
            print(json.dumps(dict(batch=batch,profile=name,slots=slots,domain=full["domainSize"],gain=full["bestDps"]["gain"],
                gap=gap,seconds=round(elapsed,3),repeat=round(latency,3),
                nativeGain=(full.get("native") or {}).get("gain"))),flush=True)
            assert abs(gap)<=1 and latency<1

        with worker(), ThreadPoolExecutor(max_workers=20) as pool:
            for batch in (1,5,10,20):
                list(pool.map(run,range(batch)))


if __name__=="__main__":
    main()
