"""Import precombat inputs offline.py will need. Run once per set of candidates."""

import json
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

from offline import BUILD, SCHEMA, DEFAULT, digest, resolve, load
from profiles import compile_profile
from trials import cases


def prepare(sim, candidates, path=DEFAULT, *, extend=False):
    cache = (
        load(path)
        if extend
        else dict(schema=SCHEMA, simc=BUILD, effects={}, loadouts={}, coefficients={})
    )
    effects = cache["effects"]
    loadouts = cache["loadouts"]
    coefficients = cache["coefficients"]
    previous = len(coefficients)
    for name, data in candidates:
        if digest(data) in loadouts:
            continue
        build = compile_profile(sim, name, data, coefficients=coefficients)
        tree, stats, params = build
        group = digest(json.dumps(params))
        effects[group] = {str(k): v for k, v in params.items()}
        loadouts[digest(data)] = dict(name=name, tree=tree, stats=stats, effects=group)
        if resolve(cache, data) != build:
            raise ValueError(name)
    with NamedTemporaryFile("w", dir=path.parent, delete=False) as f:
        json.dump(cache, f, indent=2, allow_nan=False)
        f.write("\n")
    Path(f.name).replace(path)
    print(
        len(loadouts),
        "loadouts,",
        len(effects),
        "effect sets,",
        len(coefficients) - previous,
        "spell queries",
    )


if __name__ == "__main__":
    sim, src, *extra = sys.argv[1:]
    candidates = [
        (k, d) for k, d in cases() if k.startswith(("Elkardia-", "MID1-", "MID2-"))
    ]
    candidates.extend((Path(p).stem, Path(p).read_text()) for p in extra)
    prepare(sim, candidates, extend=bool(extra) and DEFAULT.exists())
