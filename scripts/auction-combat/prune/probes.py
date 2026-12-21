"""Generate private stat dependency controls against the bundled scorer."""
import gzip
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import forever_samples


def generate():
    with gzip.open(forever_samples.CONTROLS) as f:
        profiles = json.load(f)
    for name in ("warrior-fury", "mage-fire", "priest-shadow"):
        req = profiles[name]
        player = req["raid"]["parties"][0]["players"][0]
        if "bonusStats" in player:
            raise ValueError("unexpected control bonuses")
        for targets in (1, 3):
            encounter = req["encounter"]
            encounter["targets"] = encounter["targets"][:1]*targets
            for seed in range(3241701, 3241704):
                req["simOptions"] = dict(iterations=48, randomSeed=str(seed), useLabeledRands=True)
                for index in range(-1, 39):
                    player.pop("bonusStats", None)
                    if index >= 0:
                        stats = [0]*39
                        stats[index] = 14
                        player["bonusStats"] = dict(stats=stats)
                    yield name, targets, seed, index, json.dumps(req).encode()+b"\n"


if __name__ == "__main__":
    rows = list(generate())
    elapsed, scores = forever_samples.measure(Path(sys.argv[1]), [(n, 48, r) for n, _, _, _, r in rows])
    with Path(sys.argv[2]).open("x") as out:
        json.dump([[*row[:-1], samples] for row, samples in zip(rows, scores, strict=True)], out)
    print(elapsed, len(rows), sum(map(len, scores)))
