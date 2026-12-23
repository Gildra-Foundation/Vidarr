"""Independent follow-up for close SimC leaders from the combined pool."""

from concurrent.futures import ThreadPoolExecutor
from functools import partial
import json
from pathlib import Path
import sys
import tempfile

from gear_check import measure
from offline import load
from prepare import prepare
from ring_check import rings
from trials import cases

if __name__ == "__main__":
    sim, src, rust, *names = sys.argv[1:]
    profiles = dict(cases())
    profiles.update(rings())
    candidates = [(name, profiles[name]) for name in names]
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "final.json"
        prepare(sim, candidates, path)
        run = partial(measure, cache=load(path), sim=sim, rust=rust, fights=10000)
    with ThreadPoolExecutor(2) as pool:
        results = dict(pool.map(run, enumerate(candidates, 200)))
    Path("gear_finalists.json").write_text(json.dumps(results, indent=2) + "\n")
