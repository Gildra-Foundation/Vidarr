"""Compare complete fight vectors from two builds of the offline raid scorer."""
import gzip
import json
from pathlib import Path
import subprocess
import sys
import time


def compare(before, after):
    with gzip.open(Path(__file__).with_name("controls.json.gz")) as source:
        profiles = json.load(source)
    for name, request in profiles.items():
        lines = []
        for seed in (31459, 3241701):
            request["simOptions"].update(iterations=96, randomSeed=str(seed), useLabeledRands=True)
            lines.append(json.dumps(request))
        baseline = None
        times = []
        for binary in (before, after):
            start = time.monotonic()
            output = subprocess.run([binary], input="\n".join(lines)+"\n", text=True,
                                    stdout=subprocess.PIPE, check=True, timeout=120)
            times.append(round(time.monotonic() - start, 3))
            scores = [json.loads(row)["scores"] for row in output.stdout.splitlines()]
            if len(scores) != len(lines) or any(len(row) != 96 for row in scores):
                raise ValueError(f"{name} incomplete")
            if baseline is not None and scores != baseline:
                raise ValueError(f"{name} changed fight results")
            baseline = scores
        print(json.dumps(dict(profile=name, equalFights=192, seconds=times)), flush=True)


if __name__ == "__main__":
    compare(*sys.argv[1:])
