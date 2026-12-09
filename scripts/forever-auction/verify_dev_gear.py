"""Reproduce the nine public character controls and one mixed receipt on DEV."""
import argparse
from copy import deepcopy
from http.cookiejar import CookieJar
import json
from pathlib import Path
import time
from urllib.error import HTTPError
from urllib.request import build_opener, HTTPCookieProcessor, HTTPRedirectHandler, Request

from inventory import FOREVERSIMS
from market_jobs import demos
from native_loot import NATIVE_SLOTS
from player_gear import SLOTS

ORIGIN = "https://dev.wowarcana.com"
URL = ORIGIN + "/api/wow/forever/auction"
FIELDS = ("source", "engine", "engineRevision", "revision", "mode", "slots", "budgetCopper",
          "baselineDps", "bestDps", "native", "scored", "simulationFights", "locations", "domainExhausted")


class OnlyDev(HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("Unexpected redirect from DEV")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def session():
    return build_opener(OnlyDev(), HTTPCookieProcessor(CookieJar()))


def read(client, query="", body=None):
    request = Request(URL + query, data=json.dumps(body).encode() if body else None,
                      headers={"User-Agent": "WowArcana-Dev-Verification/1.0", "Accept": "application/json",
                               "Origin": ORIGIN, "Content-Type": "application/json"})
    with client.open(request, timeout=50) as response:
        require(response.status == (202 if body else 200), "Unexpected HTTP status")
        return json.load(response)


def run(body):
    owner = session()
    options = read(owner)
    require(not options.get("saved") and not options.get("latest"), "Unexpected guest state")
    job = read(owner, body=body)
    query = "?id=" + job["id"]
    guest = session()
    read(guest)
    try:
        read(guest, query)
    except HTTPError as error:
        if error.code != 404:
            raise
    else:
        raise RuntimeError("Another guest could read this job")
    deadline = time.monotonic() + 600
    while time.monotonic() < deadline:
        job = read(owner, query)
        if job["state"] not in ("queued", "running"):
            require(job["state"] == "done", "Unfinished search")
            require(job["slots"] == body["slots"] and job["source"] == body["source"]
                    and sorted(job["locations"]) == sorted(body["locations"]), "Search scope changed")
            return job
        time.sleep(2)
    raise TimeoutError("DEV job timed out")


def check(winner, job):
    require(winner["gain"] > 1.96 * winner["gainStandardError"] >= 0, "No confirmed upgrade")
    require(abs(winner["dps"] - job["baselineDps"] - winner["gain"]) < 1e-7, "Wrong DPS delta")
    lots = winner["lots"]
    require(len(lots) == len(set(lots)) and sorted(lots) == sorted(p["id"] for p in winner["purchases"]),
            "Duplicate or missing lot")
    require(sum(p["copper"] for p in winner["purchases"]) == winner["copper"] <= job["budgetCopper"],
            "Invalid budget")
    for item in winner["changes"]:
        if item["acquisition"] == "loot":
            require(item["sources"] and all(s["location"] in job["locations"] for s in item["sources"]),
                    "Wrong loot source")


def preset(job, spec, goal, field):
    result = job[field]
    expected = {NATIVE_SLOTS[SLOTS.index(c["slot"])]: c["item"]["id"] for c in job[goal]["changes"]}
    suffixes = {NATIVE_SLOTS[SLOTS.index(c["slot"])]: c["item"]["randomSuffix"]
                for c in job[goal]["changes"] if "randomSuffix" in c["item"]}
    require(result.get("randomSuffixes", {}) == suffixes, "Different market variant")
    require(result.get("engine") == "ForeverSims" and result["revision"] == FOREVERSIMS
            and result["preset"] == spec and result["changes"] == expected
            and result["iterations"] == 750 and result["seed"] == 3241701 and result["duration"] == 120
            and abs(result["dps"] - result["baseline"] - result["gain"]) < 1e-8
            and result["standardError"] >= 0, "Invalid preset check")


def nine():
    rows = []
    for spec, profile in deepcopy(demos()).items():
        gear = profile["raid"]["parties"][0]["players"][0]["equipment"]["items"]
        old, gear[1] = gear[1], {}
        zone = "blackrock-depths" if spec in ("rogue-combat", "warrior-fury") else "scholomance"
        job = run(dict(profile=profile, source="loot", mode="full", locations=[zone], slots=[1]))
        winner = job["bestDps"]
        check(winner, job)
        preset(job, spec, "bestDps", "native")
        change, = winner["changes"]
        require(job["domainExhausted"] and winner["copper"] == 0 and not winner["lots"]
                and change["slot"] == "Neck" and change["acquisition"] == "loot", "Invalid control")
        rows.append(dict(spec=spec, removed=old, foreignGuestHTTP=404, **{k: job[k] for k in FIELDS}))
        print(spec, winner["gain"], flush=True)
    require(len({r["spec"].split("-")[0] for r in rows}) == len(rows) == 9, "Class coverage")
    return rows


def mixed():
    profile = deepcopy(demos()["mage-fire"])
    gear = profile["raid"]["parties"][0]["players"][0]["equipment"]["items"]
    gear[1], gear[10] = {}, {}
    job = run(dict(profile=profile, source="combined", house=111, budgetGold=100000, mode="quick",
                   locations=["scholomance", "dire-maul"], slots=[1, 10]))
    winner = job["bestValue"]
    check(winner, job)
    require(winner["copper"] > 0 and len(winner["changes"]) == 2 and
            {i["slot"] for i in winner["changes"]} == {"Neck", "Finger1"} and
            {i["acquisition"] for i in winner["changes"]} == {"market", "loot"},
            "Current market did not yield a mixed receipt")
    check(job["bestDps"], job)
    preset(job, "mage-fire", "bestDps", "native")
    preset(job, "mage-fire", "bestValue", "nativeValue")
    extra = ("bestValue", "nativeValue", "house", "region", "marketUpdated", "expiresAt")
    return dict(control="mage-fire with Neck and Finger1 cleared", foreignGuestHTTP=404,
                **{k: job[k] for k in FIELDS + extra})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(exist_ok=True, parents=True)
    for name, verify in (("nine", nine), ("mixed", mixed)):
        (args.output / f"forever-{name}-dev.json").write_text(json.dumps(verify(), indent=2) + "\n")
