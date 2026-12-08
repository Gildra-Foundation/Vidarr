"""Stop and resume a real mixed DEV job, using the same buyouts as an uninterrupted control."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import time
from urllib.error import HTTPError
from urllib.request import Request

from verify_dev_gear import ORIGIN, URL, demos, read, require, session


def stop(owner, query):
    with owner.open(Request(URL + query, method="DELETE", headers={"Origin": ORIGIN, "User-Agent": "WowArcana-Dev-Verification/1.0", "Accept": "application/json"}), timeout=30) as reply:
        require(reply.status == 200, "Unexpected cancellation response")
        return json.load(reply)


def denied(status, action):
    try:
        action()
    except HTTPError as exc:
        require(exc.code == status, "Unexpected rejection")
        return exc.code
    raise ValueError("Unauthorized or duplicate operation accepted")


def wait(owner, query, checkpoint):
    deadline = time.monotonic() + 600
    while time.monotonic() < deadline:
        job = read(owner, query)
        if checkpoint and job["state"] == "running" and job.get("stage") == "simulate" and "earlyCursor" in job:
            return job
        if job["state"] not in ("queued", "running"):
            require(not checkpoint and job["state"] == "done", "Missing checkpoint or unfinished search")
            return job
        time.sleep(0.75 if checkpoint else 2)
    raise TimeoutError("Mixed search timed out")


def verify(out):
    original = json.loads((out / "forever-mixed-dev.json").read_bytes())
    owner, guest = session(), session()
    for client in (owner, guest):
        options = read(client)
        require(not options.get("latest") and not options.get("saved"), "Unexpected guest state")
    profile = deepcopy(demos()["mage-fire"])
    gear = profile["raid"]["parties"][0]["players"][0]["equipment"]["items"]
    gear[1], gear[10] = {}, {}
    job = read(owner, body=dict(profile=profile, source="combined", house=111, budgetGold=100000,
                                mode="quick", locations=["scholomance", "dire-maul"], slots=[1, 10]))
    query = "?id=" + job["id"]
    request = dict(resume=job["id"])
    other_stop = denied(404, lambda: stop(guest, query))
    progress = wait(owner, query, True)
    stopped = stop(owner, query)
    require(stopped["state"] == "cancelled" and stopped["canResume"], "Snapshot not retained")
    other_resume = denied(400, lambda: read(guest, body=request))
    resumed = read(owner, body=request)
    require(job["id"] != resumed["id"] and not read(owner, query)["canResume"], "Reused continuation")
    duplicate = denied(400, lambda: read(owner, body=request))
    for k in ("revision", "marketUpdated", "expiresAt", "slots", "locations", "budgetCopper", "source", "mode"):
        require(progress[k] == stopped[k] == resumed[k] == original[k], "Checkpoint drift in " + k)
    print("Validated cancellation, guest denial and single-use continuation", flush=True)
    query = "?id=" + resumed["id"]
    other_read = denied(404, lambda: read(guest, query))
    result = wait(owner, query, False)
    fields = ("source", "revision", "engineRevision", "slots", "locations", "mode", "marketUpdated", "expiresAt",
              "house", "region", "budgetCopper", "baselineDps", "bestDps", "bestValue", "native", "nativeValue",
              "domainExhausted", "scored")
    for key in fields:
        require(result[key] == original[key], "Control mismatch in " + key)
    require(not result["canResume"] and not read(guest).get("latest"), "Unexpected residual access")
    evidence = dict(checkpoint=progress["stage"], stopped=stopped["state"], continuation=result["state"],
                    foreignStop=other_stop, foreignResume=other_resume, foreignRead=other_read, duplicate=duplicate,
                    result={k:result[k] for k in fields})
    (out / "forever-mixed-resume.json").write_text(json.dumps(evidence, indent=2) + "\n")
    print("PASS")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    verify(parser.parse_args().out)
