"""Cross-check the generated public mapping on real ordered WoWSims fights."""
import gzip
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import forever_samples
sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"forever-auction"))
from neck_equivalence import SCORER, TABLE
from pair_release import checksum


def main(binary, generated):
    if checksum(binary) != SCORER:
        raise ValueError("unapproved build")
    observed = {}
    for src, groups in json.loads(generated.read_bytes()).items():
        for dest, suffixes in groups.items():
            for suffix in suffixes:
                if (int(src), suffix) in observed:
                    raise ValueError("ambiguous certificate")
                observed[int(src), suffix] = int(dest)
    if observed != TABLE:
        raise ValueError("regenerate passive-necks.json")
    with gzip.open(forever_samples.CONTROLS) as f:
        actor = json.load(f)["warrior-fury"]
    def jobs():
        for i, ((src, suffix), dest) in enumerate(sorted(TABLE.items())):
            encounter = actor["encounter"]
            encounter["targets"] = encounter["targets"][:1]*(3 if i%2 else 1)
            actor["simOptions"] = dict(iterations=8, randomSeed=str(3241701+i%3), useLabeledRands=True)
            for item in (src, dest):
                gear = actor["raid"]["parties"][0]["players"][0]["equipment"]["items"]
                gear[1] = dict(id=item, randomSuffix=suffix)
                yield "neck", 8, json.dumps(actor).encode()+b"\n"
    elapsed, scores = forever_samples.measure(binary, jobs())
    if scores[::2] != scores[1::2]:
        raise ValueError("ordered samples changed")
    print(len(scores)//2, sum(map(len, scores)), elapsed)


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
