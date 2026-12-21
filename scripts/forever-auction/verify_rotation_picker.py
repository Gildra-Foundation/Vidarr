"""Opt-in local DEV test. Uses only public demo gear, one isolated guest and real searches."""
import http.cookiejar
import json
import os
import time
from urllib.request import build_opener, HTTPCookieProcessor, Request

port = int(os.environ["GILDRA_LOCAL_PICKER_PORT"])
endpoint = f"http://127.0.0.1:{port}/api/wow/forever/auction"
jar = http.cookiejar.CookieJar()
client = build_opener(HTTPCookieProcessor(jar))


def api(path="", body=None):
    req = Request(endpoint+path, data=json.dumps(body).encode() if body else None,
                  headers={"Content-Type": "application/json"})
    with client.open(req, timeout=60) as response:
        return json.load(response)


def run(source, mode, locations, enhanced=False):
    policy = dict(version=1, edition="forever", spec="warrior-fury", mode="priority",
                  rules=[dict(ability=a, conditions=[]) for a in ("bloodthirst", "whirlwind")],
                  buffs=[], consumables=False, trinkets=True)
    job = api(body=dict(source=source, mode=mode, house=111, slots=[1], demo="warrior-fury",
                        locations=locations, budgetGold=4, combatPolicy=policy, enhanced=enhanced,
                        encounter=dict(scenario="single-target", fightLengthSeconds=30, targets=1)))
    start = time.monotonic()
    while job["state"] in ("running", "queued") and time.monotonic()-start < 240:
        time.sleep(1)
        job = api("?id="+job["id"])
    if job["state"] != "done" or job.get("combatPolicy") != policy:
        raise RuntimeError((job["state"], job.get("reason")))
    winner = job["bestDps"]
    print(source, mode, enhanced, job["baselineDps"], winner["dps"], winner["copper"], job["visited"],
          job["simulationFights"], job["cacheHits"], job["elapsedSeconds"], flush=True)
    assert winner["copper"] <= 40000
    return job


if __name__ == "__main__":
    api()
    # Match Chromium secure-context behaviour on the isolated loopback origin.
    for cookie in jar:
        if cookie.domain == "127.0.0.1":
            cookie.secure = False
    quick = run("market", "quick", [])
    full = run("market", "full", [])
    assert full["domainExhausted"]
    assert quick["baselineDps"] == full["baselineDps"]
    assert quick["bestDps"] == full["bestDps"]
    assert quick["bestValue"] == full["bestValue"]
    run("loot", "full", ["blackrock-depths"])
    run("loot", "full", ["onyxias-lair"])
    run("combined", "full", ["blackrock-depths", "onyxias-lair"])
    run("market", "full", [], True)
