"""Replay a full wrist search per raid and a combined zero-budget search on DEV."""
import json
from pathlib import Path
import sys
import time
from urllib.error import HTTPError

from loot_sources import locations
from verify_armor_swaps import control
from verify_dev_gear import FIELDS, check, read, require, run, session


def verify(folder):
    folder.mkdir(exist_ok=True)
    owner = session()
    raids = {r["id"]:r["count"] for r in read(owner)["locations"] if r["kind"] == "raid"}
    require(raids == {"barrow-deeps":50, "hyjal-summit":191, "onyxias-lair":17}, "Unexpected DEV raids")
    base = dict(profile=control("mage-fire", 5), source="loot", mode="full", slots=[5])
    for ids in (["unknown", *raids], ["barrow-deeps"]*2, []):
        try:
            read(owner, body=dict(base, locations=ids))
        except HTTPError as exc:
            with exc:
                require(exc.code == 400 and json.load(exc)["error"] == "Select verified Forever locations",
                        "Unexpected rejection")
        else:
            raise RuntimeError("Invalid raid selection accepted")
    runs = {}
    for key in [*raids, "combined", "scholomance"]:
        body = dict(base, locations=[key])
        if key == "combined":
            body.update(source=key, locations=list(raids), budgetGold=0, house=111)
        start = time.monotonic()
        job = run(body)
        winner = job["bestDps"]
        check(winner, job)
        change, = winner["changes"]
        routes = change["sources"]
        ident = change["item"]["id"]
        require(job["mode"] == "full" and job["domainExhausted"] and job["budgetCopper"] == 0
                and winner["copper"] == 0 and not winner["lots"] and not winner["purchases"]
                and change["slot"] == "Wrist" and change["acquisition"] == "loot"
                and routes, "Incorrect winner")
        for route in routes:
            zone = locations()[route["location"]]
            require(route["kind"] == zone["kind"] and route["zoneId"] == zone["zoneId"]
                    and any(d["id"] == ident and d["npcId"] == route["npcId"] and d["boss"] == route["boss"]
                            and d.get("evidence", zone["source"]) == route["evidence"] for d in zone["drops"]),
                    "Incorrect loot source")
        record = job["records"][str(ident)]
        require(record and record["id"] == ident and (record.get("localIcon") or record.get("icon")),
                "Missing tooltip or icon")
        row = {k:job[k] for k in FIELDS if k in job}
        row.update(seconds=round(time.monotonic()-start, 2), foreignGuestHTTP=404,
                   record=bool(job.get("records", {}).get(str(ident))))
        print(key, row["seconds"], change["name"], winner["gain"], [r["boss"] for r in routes], row["record"], flush=True)
        runs[key] = row
        (folder/"runs.json").write_text(json.dumps(runs, indent=2)+"\n")
    require(len({r["revision"] for r in runs.values()}) == 1, "Mixed builds")
    (folder/"forever-raids-dev.json").write_text(json.dumps({k:runs[k] for k in raids}, indent=2)+"\n")


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
