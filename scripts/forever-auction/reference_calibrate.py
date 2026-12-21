"""Measure all 39 raw game fields by character bonus and independent equipment-slot probes."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import gzip
import json
import math
from pathlib import Path
import statistics
import subprocess

from calibrate import COVERAGE
from slot_ratings import write_archive

CONTROLS = Path(__file__).with_name("reference") / "controls.json.gz"
FIELDS = sorted(COVERAGE["marketStatIndices"].items(), key=lambda entry: entry[1])


class Reference:
    def __init__(self, binary):
        self.binary = binary

    def __enter__(self):
        self.worker = subprocess.Popen([self.binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        return self

    def __exit__(self, *exc):
        self.worker.stdin.close()
        self.worker.stdout.close()
        self.worker.wait()

    def score(self, request):
        self.worker.stdin.write(json.dumps(request,separators=(",",":"),allow_nan=False)+"\n")
        self.worker.stdin.flush()
        line = self.worker.stdout.readline()
        if not line:
            raise RuntimeError(f"Reference scorer exited with {self.worker.wait()}")
        response = json.loads(line)
        if "error" in response:
            raise ValueError(response["error"])
        scores = response["scores"]
        if len(scores) != request["simOptions"]["iterations"] or not all(math.isfinite(x) for x in scores):
            raise ValueError("Invalid reference fight samples")
        return scores


def fork_player(request):
    """Fork the path to the player. Simulators only read unaffected subtrees."""
    raid = request["raid"]
    parties = raid["parties"].copy()
    players = parties[0]["players"].copy()
    player = players[0] = players[0].copy()
    parties[0] = dict(parties[0], players=players)
    return dict(request, raid=dict(raid, parties=parties)), player


def perturb(request, index, step, slot=None):
    if type(index) is not int or not 0 <= index < len(FIELDS):
        raise ValueError("Unknown raw game stat")
    if type(step) not in (int,float) or not step or not math.isfinite(step):
        raise ValueError("Expected a finite nonzero stat increment")
    trial, player = fork_player(request)
    if slot is None:
        bonus = player["bonusStats"] = player.get("bonusStats", {}).copy()
        stats = bonus["stats"] = list(bonus.get("stats", ()))
        stats.extend([0] * (len(FIELDS)-len(stats)))
        stats[index] += step
    else:
        items = player["equipment"]["items"].copy()
        player["equipment"] = dict(player["equipment"], items=items)
        if type(slot) is not int or not 0 <= slot < len(items):
            raise ValueError("Unknown equipment slot")
        item = items[slot] = items[slot].copy()
        if not item.get("id") or "gildraProbeAmount" in item or "gildraProbeStat" in item:
            raise ValueError("Select an occupied slot without an existing probe")
        item.update(gildraProbeStat=index, gildraProbeAmount=step)
    return trial


def weights(scorer, profile, name, placements):
    request = deepcopy(profile)
    n = 24 if placements else 48
    slots = [i for i,it in enumerate(request["raid"]["parties"][0]["players"][0]["equipment"]["items"]) if it.get("id")]
    runs = ((2351101,(4,)),(2471101,(14,))) if placements else ((1923101,(4,14)),(2173101,(4,14)))
    controls, rows = [],[]
    for seed,steps in runs:
        request["simOptions"].update(iterations=n,randomSeed=str(seed))
        base = scorer.score(request)
        if min(base) <= 0:
            raise ValueError(f"{name} control did not deal damage in every fight")
        controls.append(dict(seed=seed,dps=statistics.mean(base)))
        for stat,index in FIELDS:
            for step in steps:
                general = scorer.score(perturb(request,index,step))
                for slot in slots if placements else [None]:
                    trial = general if slot is None else scorer.score(perturb(request,index,step,slot))
                    deltas = [(b-a)/step for a,b in zip(base,trial,strict=True)]
                    row = dict(seed=seed,step=step,stat=stat,dpsPerUnit=statistics.mean(deltas),
                               se=statistics.stdev(deltas)/math.sqrt(n))
                    if slot is None:
                        row["equalFights"] = deltas.count(0)
                    else:
                        errors = [b-a for a,b in zip(general,trial,strict=True)]
                        row.update(slot=slot,equalPlayerFights=errors.count(0),maxAbsDifference=max(map(abs,errors)),
                                   meanDifference=statistics.mean(errors))
                    rows.append(row)
        if scorer.score(request) != base:
            raise ValueError(f"{name} control changed after probes")
    return dict(profile=name,controls=controls,weights=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--check",action="store_true")
    parser.add_argument("--controls",type=Path,default=CONTROLS)
    args = parser.parse_args()
    version = (args.bundle/"WOWSIMS-REVISION").read_text().strip()
    if version != COVERAGE["revisions"]["wowSims"]:
        raise ValueError("Unexpected reference revision")
    profiles = json.loads(gzip.decompress(args.controls.read_bytes()))
    def run(name):
        with Reference(args.bundle/"score") as engine:
            raw = weights(engine,profiles[name],name,False)
            slots = weights(engine,profiles[name],name,True)
        print(name,len(raw["weights"]),len(slots["weights"]),flush=True)
        return dict(raw=raw,slots=slots)
    with ThreadPoolExecutor(2) as pool:
        report = dict(wowSims=version,cases=dict(zip(sorted(profiles),pool.map(run,sorted(profiles)),strict=True)))
    if args.check:
        if report != json.loads(gzip.decompress(args.output.read_bytes())):
            raise ValueError("Measurements diverged from the class controls")
    else:
        write_archive(args.output,report)


if __name__ == "__main__":
    main()
