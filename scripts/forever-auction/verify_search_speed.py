"""Private queue load test. Run in an isolated Forever release with both engines."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import threading
import time

from market_jobs import Jobs, demos, supervise, validate
from variants import MarketCatalog


def main():
    revision = Path("REVISION").read_text().strip()
    catalog = MarketCatalog.load(Path(os.environ["FOREVER_DATABASE"]))
    character = deepcopy(demos()["mage-fire"])
    character["raid"]["parties"][0]["players"][0]["equipment"]["items"][5] = {}
    body = validate(dict(profile=character, source="loot", mode="full", locations=["onyxias-lair"],
                         slots=[5]), catalog, {})
    with tempfile.TemporaryDirectory() as state:
        os.environ["FOREVER_STATE"] = state
        queue = Jobs(state, revision)
        queue.initialize()
        owners = [f"private-{i}" for i in range(20)]

        def submit(owner):
            try:
                return owner, queue.add(owner, body)
            except OverflowError as error:
                if str(error) != "Search queue is full":
                    raise
                return owner, None

        def verify(owner, job, reused):
            deadline = time.monotonic()+180
            while time.monotonic()<deadline:
                row = queue.get(job, owner)
                if row["state"] not in ("queued", "running"):
                    break
                time.sleep(.25)
            assert row["state"] == "done", row["state"]
            assert bool(row.get("resultReused")) == reused
            assert row["bestDps"]["changes"][0]["item"]["id"] == 279047
            assert queue.get(job, "stranger") is None
            return row["bestDps"]

        with ThreadPoolExecutor(max_workers=20) as pool:
            burst = list(pool.map(submit, owners))
            admitted = [(owner, job) for owner, job in burst if job]
            deferred = [owner for owner, job in burst if not job]
            assert len(admitted)==12 and len(deferred)==8
            start = time.monotonic()
            threading.Thread(target=supervise,args=(queue,),daemon=True).start()
            results = list(pool.map(lambda pair: verify(*pair, False), admitted))
            print(json.dumps(dict(cold=len(admitted), deferred=len(deferred),
                                  seconds=round(time.monotonic()-start,3))),flush=True)
            for pair in pool.map(submit, deferred):
                results.append(verify(*pair, False))
            assert all(row == results[0] for row in results)
            for count in (1,5,10,20):
                start = time.monotonic()
                for pair in pool.map(submit, owners[:count]):
                    assert verify(*pair, True) == results[0]
                print(json.dumps(dict(repeated=count,seconds=round(time.monotonic()-start,3))),flush=True)


if __name__=="__main__":
    main()
