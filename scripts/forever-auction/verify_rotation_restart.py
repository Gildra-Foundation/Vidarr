"""Opt-in isolated worker restart test. Run from a built release with FOREVER_DATABASE."""
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

from market_jobs import Jobs, MarketCatalog, validate


def verify():
    release = Path(__file__).resolve().parent
    revision = (release / "REVISION").read_text().strip()
    catalog = MarketCatalog.load(Path(os.environ["FOREVER_DATABASE"]))
    config = dict(version=1, edition="forever", spec="warrior-fury", mode="priority",
                  rules=[dict(ability=a, conditions=[]) for a in ("bloodthirst", "whirlwind")],
                  trinkets=True, consumables=False, buffs=[], reactionMs=200)
    encounter = dict(scenario="aoe", fightLengthSeconds=600, targets=8)
    body = dict(demo="warrior-fury", source="loot", locations=["blackrock-depths"],
                slots=[1], mode="full", combatPolicy=config, encounter=encounter)
    owner = "a"*64
    with tempfile.TemporaryDirectory() as state:
        env = dict(os.environ, FOREVER_STATE=state, GOMAXPROCS="2")
        jobs = Jobs(state, revision)
        jobs.initialize()
        job = jobs.add(owner, validate(body, catalog, {}))
        assert jobs.take() == job
        command = [sys.executable, "-B", str(release / "market_jobs.py"), job]
        worker = subprocess.Popen(command, env=env, start_new_session=True)
        try:
            until = time.monotonic()+60
            while worker.poll() is None and time.monotonic()<until:
                if jobs.pinned_bytes(job) is not None:
                    break
                time.sleep(.025)
            assert worker.poll() is None and jobs.pinned_bytes(job) is not None
        finally:
            if worker.poll() is None:
                os.killpg(worker.pid, signal.SIGTERM)
            worker.wait(timeout=10)
        assert jobs.get(job, owner)["state"] == "running"
        jobs = Jobs(state, revision)
        jobs.initialize()
        assert jobs.get(job, owner)["state"] == "queued"
        assert jobs.take() == job
        start = time.monotonic()
        subprocess.run(command, env=env, timeout=240, check=True)
        result = jobs.get(job, owner)
        assert result["state"] == "done", result.get("reason")
        assert result["restarted"] == 1
        assert result["combatPolicy"] == config and result["rotationEncounter"] == encounter
        assert result["domainExhausted"] and result["iterations"] == 750
        assert result["baselineDps"] > 0 and result["simulationFights"] > 0
        assert jobs.get(job, "b"*64) is None
        assert jobs.take() is None
        print("Recovered", result["visited"], result["simulationFights"], result["baselineDps"],
              result["baselineSE"], round(time.monotonic()-start, 3))


if __name__ == "__main__":
    verify()
