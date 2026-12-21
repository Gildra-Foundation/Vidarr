"""Run only with an isolated Forever release, private state and no network."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import tempfile
import threading
import time

from market_jobs import Jobs, demos, validate
from player_gear import SLOTS
from variants import MarketCatalog
from verify_mixed_queue import worker


def main():
    catalog = MarketCatalog.load(Path(os.environ["FOREVER_DATABASE"]))
    profiles = list(demos().items())
    revision = Path("REVISION").read_text().strip()
    for size in (5, 10, 20):
        with tempfile.TemporaryDirectory() as state:
            os.environ["FOREVER_STATE"] = state
            jobs = Jobs(state, revision)
            jobs.initialize()
            barrier = threading.Barrier(size, timeout=30)

            def search(index):
                name, profile = profiles[index % len(profiles)]
                owner = f"load-{size}-{index}"
                request = validate(dict(profile=profile, source="loot", mode="quick",
                                        locations=["barrow-deeps", "onyxias-lair", "hyjal-summit"],
                                        slots=list(range(len(SLOTS)))), catalog, {})
                barrier.wait()
                start = time.monotonic()
                retries = 0
                while True:
                    try:
                        key = jobs.add(owner, request)
                        break
                    except OverflowError as exc:
                        if str(exc) != "Search queue is full" or time.monotonic()-start > 1800:
                            raise
                        retries += 1
                        time.sleep(1)
                admitted = time.monotonic()
                assert jobs.get(key, "other") is None
                running = first = None
                while True:
                    row = jobs.get(key, owner)
                    elapsed = round(time.monotonic()-start, 3)
                    if row["state"] != "queued" and running is None:
                        running = elapsed
                    if first is None and (row.get("bestDps") or {}).get("gain", 0) > 0:
                        first = elapsed
                    if row["state"] not in ("queued", "running") or elapsed > 2400:
                        break
                    time.sleep(.5)
                print(json.dumps(dict(batch=size, index=index, profile=name, retries=retries,
                                      admitted=round(admitted-start, 3), running=running, first=first,
                                      seconds=elapsed, state=row["state"], reason=row.get("reason"),
                                      gain=(row.get("bestDps") or {}).get("gain"),
                                      reused=bool(row.get("resultReused")))), flush=True)
                assert row["state"] == "done" and not row.get("resultReused")

            with worker(), ThreadPoolExecutor(max_workers=size) as pool:
                list(pool.map(search, range(size)))


if __name__ == "__main__":
    main()
