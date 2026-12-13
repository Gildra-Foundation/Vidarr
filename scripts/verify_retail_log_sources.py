"""Inspect pinned public Midnight fixtures without retaining raw events or player identifiers."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
from pathlib import Path
import re
from urllib.request import urlopen
import zipfile

REPO = "RaiderIO/keystone.guru"
REVISION = "4cd5c3dd2007bdb5fc0fcad9c2e037363f5d41a7"
SAMPLE = ("javierGuerraDevelop/low-latency-event-processing-engine","074613d6b7509c87181964568aaeb0e42194b70f",
          "sample_logs/combat_log_sample.txt","38077fefeddd1b4260c10807582330b93aa5f053")


def inspect(source):
    repo,commit,path,sha = source
    url = f"https://raw.githubusercontent.com/{repo}/{commit}/{path}"
    with urlopen(url,timeout=30) as response:
        raw = response.read(8_000_001)
    if len(raw)>8_000_000 or hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()!=sha:
        raise ValueError("Unexpected Git object")
    evidence = dict(url=url,sha256=hashlib.sha256(raw).hexdigest())
    if path.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            entry, = [f for f in archive.infolist() if f.filename.endswith(".txt") and f.file_size>10000]
            with archive.open(entry) as stream:
                raw = stream.readline(2048)
        evidence["scope"] = "header"
    else:
        if path.endswith(".json"):
            evidence["fields"] = sorted(json.loads(raw))
        evidence.update(scope="file",heal=raw.count(b"SPELL_HEAL"),damage=raw.count(b"SPELL_DAMAGE"))
    versions = re.findall(rb"BUILD_VERSION,([0-9.]+)",raw)
    return evidence | dict(builds=sorted({v.decode("ascii") for v in versions}))


def run(report):
    with urlopen(f"https://api.github.com/repos/{REPO}/git/trees/{REVISION}?recursive=1",timeout=30) as response:
        tree = json.load(response)
    if tree["truncated"] or tree["sha"]!=REVISION:
        raise ValueError("Incomplete tree")
    sources = [(REPO,REVISION,r["path"],r["sha"]) for r in tree["tree"] if r["type"]=="blob" and (
        re.fullmatch(r"tests/CombatLogs/mn_[^/]+/[^/]+\.zip",r["path"])
        or re.search(r"/APICombatLogController/Fixtures/[^/]+/midnight_s2_[^/]+\.json$",r["path"]))]
    with ThreadPoolExecutor(3) as pool:
        rows = list(pool.map(inspect,[*sources,SAMPLE]))
    if len(rows)!=20 or sum(r["scope"]=="header" for r in rows)!=2:
        raise ValueError("Unexpected fixture coverage")
    candidates = [r["sha256"] for r in rows if any(v.split(".")[:3]==["12","1","7"] for v in r["builds"])]
    report.write_text(json.dumps(dict(rows=rows,requiresReview=candidates),indent=2)+"\n")
    print(len(rows),"files,",len(candidates),"matching version headers for further review")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report",type=Path)
    run(parser.parse_args().report)
