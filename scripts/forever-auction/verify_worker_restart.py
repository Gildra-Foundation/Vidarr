"""Kill a private combat subprocess after its first checkpoint. No live jobs."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

from market_jobs import Jobs, demos, validate
from variants import MarketCatalog


def main():
    revision = Path("REVISION").read_text().strip()
    catalog = MarketCatalog.load(Path(os.environ["FOREVER_DATABASE"]))
    query = validate(dict(profile=demos()["mage-fire"], source="loot", mode="quick",
                          slots=list(range(17)), locations=["hyjal-summit", "onyxias-lair"]), catalog, {})
    with tempfile.TemporaryDirectory() as state:
        env = dict(os.environ, FOREVER_STATE=state)
        jobs = Jobs(state, revision)
        jobs.initialize()
        key = jobs.add("recovery", query)
        assert jobs.take() == key
        cmd = [sys.executable, "market_jobs.py", key]
        with subprocess.Popen(cmd, start_new_session=True, env=env) as proc:
            try:
                deadline = time.monotonic() + 90
                while time.monotonic() < deadline and proc.poll() is None:
                    row = jobs.get(key, "recovery")
                    if row.get("simulationFights", 0) > 0 and row["state"] == "running":
                        break
                    time.sleep(.05)
                else:
                    raise RuntimeError("No live combat checkpoint")
            finally:
                if proc.poll() is None:
                    os.killpg(proc.pid, signal.SIGKILL)
        jobs = Jobs(state, revision)
        jobs.initialize()
        assert jobs.get(key, "another") is None
        assert jobs.take() == key
        subprocess.run(cmd, check=True, timeout=180, env=env)
        recovered = jobs.get(key, "recovery")
        assert recovered["state"] == "done" and recovered["restarted"] == 1
        control = jobs.add("control", query)
        assert jobs.take() == control
        subprocess.run([*cmd[:-1], control], check=True, timeout=180, env=env)
        fresh = jobs.get(control, "control")
        assert fresh["state"] == "done" and not fresh.get("resultReused")
        assert fresh["bestDps"] == recovered["bestDps"]
        assert jobs.take() is None
        print(json.dumps(dict(killedAfterFights=row["simulationFights"], equal=True,
                              gain=fresh["bestDps"]["gain"], state=recovered["state"])))


if __name__ == "__main__":
    main()
