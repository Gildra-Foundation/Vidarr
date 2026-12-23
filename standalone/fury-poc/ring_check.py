"""Additional controlled replacements with original upgrades on the first ring."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import tempfile

from functools import partial
from gear_check import measure
from offline import load
from prepare import prepare
from trials import cases, item, replace


def rings():
    profiles = dict(cases())
    for name, level in (("Elkardia", 149), ("MID1", 299), ("MID2", 354)):
        base = profiles[name + "-base"]
        upgrades = "" if name == "Elkardia" else ",gem_id=240900,enchant_id=7967"
        for label, ident in (
            ("wilderloop", 249620),
            ("spiritseal", 249622),
            ("bifurcation", 251115),
        ):
            yield name + "-" + label, replace(
                base, "finger1", item(ident, level) + upgrades
            )


if __name__ == "__main__":
    sim, src, rust = sys.argv[1:]
    candidates = list(rings())
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "extra.json"
        prepare(sim, candidates, path)
        run = partial(measure, cache=load(path), sim=sim, rust=rust)
    with ThreadPoolExecutor(3) as pool:
        results = dict(pool.map(run, enumerate(candidates, 100)))
    Path("ring_samples.json").write_text(json.dumps(results, indent=2) + "\n")
