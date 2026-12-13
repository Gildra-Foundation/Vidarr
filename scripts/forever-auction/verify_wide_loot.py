"""Measure all-slot raid searches inside a disposable dev release. Defaults to all demo profiles."""
import json
import os
from pathlib import Path
import sys
import tempfile
import time

from market_jobs import Jobs, demos, validate
from player_gear import SLOTS
from variants import MarketCatalog
from verify_mixed_queue import worker


def measure(jobs, catalog, name, profile):
    request = validate(dict(profile=profile, source="loot", mode="quick",
                            locations=["barrow-deeps", "onyxias-lair", "hyjal-summit"],
                            slots=list(range(len(SLOTS)))), catalog, {})
    start = time.monotonic()
    key = jobs.add(name, request)
    first = None
    while True:
        result = jobs.get(key, name)
        elapsed = time.monotonic() - start
        if first is None and (result.get("bestDps") or {}).get("gain", 0) > 0:
            first = round(elapsed, 3)
        if result["state"] not in ("queued", "running"):
            break
        if elapsed > 360:
            print(json.dumps(dict(profile=name, status="timeout", elapsed=round(elapsed, 3),
                                  first=first, roundDone=result.get("roundDone"),
                                  roundTotal=result.get("roundTotal"), fights=result.get("simulationFights"),
                                  provisionalGain=(result.get("bestDps") or {}).get("gain"))), flush=True)
            raise TimeoutError(name)
        time.sleep(0.2)
    assert result["state"] == "done", (name, result.get("reason"))
    again = time.monotonic()
    repeat = jobs.get(jobs.add(name, request), name)
    latency = time.monotonic() - again
    assert repeat.get("resultReused") and repeat["bestDps"] == result["bestDps"]
    print(json.dumps(dict(profile=name, seconds=round(elapsed, 3), repeat=round(latency, 3),
                          first=first, domain=result["domainSize"], gain=result["bestDps"]["gain"],
                          scored=result["scored"], exhaustive=result["domainExhausted"])), flush=True)
    assert latency < 1, (name, latency)


def main(names):
    catalog = MarketCatalog.load(Path(os.environ["FOREVER_DATABASE"]))
    profiles = demos()
    unfinished = []
    for name in names or sorted(profiles):
        # A timed-out job must not consume the next profile's measurement window.
        with tempfile.TemporaryDirectory() as state:
            os.environ["FOREVER_STATE"] = state
            jobs = Jobs(state, Path("REVISION").read_text().strip())
            jobs.initialize()
            with worker():
                try:
                    measure(jobs, catalog, name, profiles[name])
                except TimeoutError:
                    unfinished.append(name)
    if unfinished:
        raise TimeoutError(unfinished)


if __name__ == "__main__":
    main(sys.argv[1:])
