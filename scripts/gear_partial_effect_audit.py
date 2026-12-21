"""Reconcile the Ebon Hilt DEV release against its predecessor and paired replay."""
import hashlib
import itertools
import json
import math


def require(ok, message):
    if not ok:
        raise ValueError(message)


def audit(folder, previous):
    def read(name):
        return json.loads((folder/(name+".json")).read_bytes())

    for phase in ("before","after","final"):
        smoke = read("smoke-"+phase)
        expected = previous if phase=="before" else previous | {"webImage":"wowarcana-dev-web:da4282ab9"}
        require(smoke==expected | {"checkedAt":smoke["checkedAt"]},"DEV responses or services changed")
    for filename,checksum in (
        ("replay.json","e43787f0820b8025ab15ff4b593ccaad0c49d37ef5525f78a2f537b7ef4fb146"),
        ("native.jsonl","b21cae31fde69bedaf987b716eaf3f0b5a2461194690c0308a050291cd2b4e14"),
        ("primary.jsonl","abe2e39aa9a8bb55abd828c31dd3c4fc168c72bb8329cc9be83925b09771845c"),
        ("seeds.jsonl","2f3da4796e2619de5ae5a5af312bf88d344a5c3cb6e3d763ba6bbc110450acd2"),
        ("summary.json","826c1fde7c9da3772ea8524d11e9e7d4ab0cfeff57eebf9a244243090b18aa46"),
        ("comparison.csv","7842f8674da82028652e81e500a4d861ce25fdfe19e40e3459681fae1eee2975")):
        require(hashlib.sha256((folder/filename).read_bytes()).hexdigest()==checksum,"Changed "+filename)
    replay = read("replay")
    before,after = read("ui/before"),read("ui/after")
    require(before["runs"]==after["runs"],"Changed recommendations")
    for run,row in zip(after["runs"],replay["rows"],strict=True):
        job = run["data"]
        best = job["bestDps"]
        change, = best["changes"]
        require(run["guestHTTP"]==404 and run["name"]==("partial" if row["old"] else "clean")
                and job["revision"]==previous["foreverWorker"] and job["engineRevision"]==replay["source"]["revision"]
                and job["slots"]==[14] and job["locations"]==["blackmaw-hold"] and job["domainExhausted"]
                and job["simulationFights"]==1500 and job["scored"]==2 and best["copper"]==0
                and change["oldItem"].get("id",0)==row["old"] and change["item"]=={"id":280068}
                and change["sources"][0]["npcId"]==247209 and change["slot"]=="MainHand"
                and math.isclose(best["gain"],row["delta"]["dpsPerUnit"],abs_tol=1e-10)
                and math.isclose(best["gainStandardError"],row["delta"]["standardError"],abs_tol=1e-10),
                "Guest isolation, selection or replay mismatch")
    for phase,data in (("before",before),("after",after)):
        missing = set(itertools.product(("partial","clean"),("ru","en"),(390,1440)))
        for s in data["shots"]:
            case,lang,width = s["name"],s["lang"],s["width"]
            missing.remove((case,lang,width))
            warn = phase=="after" and case=="partial"
            labels = ["Эффект не проверен" if lang=="ru" else "Unverified effect"] if phase=="after" else []
            phrase = "надетой вещи" if lang=="ru" else "equipped item"
            require(s["scope"]==("old" if warn else None) and (phrase in s["text"] if warn else s["text"] is None)
                    and s["saved"]==len(labels) and s["labels"]==labels and not s["errors"] and s["overflow"]==0,
                    "Unexpected effects warning or layout")
            for suffix in (["","-compare"] if case=="clean" else [""]):
                png = folder/"ui"/f"{phase}-{case}-{lang}-{width}{suffix}.png"
                require(png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"),"Missing screenshot")
        require(not missing,"Missing viewport")
    return smoke
