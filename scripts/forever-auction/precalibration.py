"""Private, resumable raw-stat probes. Market-dependent models stay in the search."""
import hashlib
import json
import math

from combat_batches import WINDOW, batch


def weight_key(request, revision, fields, seeds, steps, iterations):
    # The probes supply their own seeds and counts. Keep encounter, gear, buffs,
    # rotation, pets, talents and the random stream policy in the identity.
    options = {k:v for k,v in request["simOptions"].items() if k not in ("randomSeed","iterations")}
    context = dict(request=dict(request,simOptions=options),engine=revision,
                   fields=fields,seeds=seeds,steps=steps,iterations=iterations,protocol=2)
    return hashlib.sha256(json.dumps(context,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()


class Probes:
    """A completed window is atomic. Never turn partial observations into weights."""
    def __init__(self, engine, cache, key, fields, seeds, steps, iterations, *, writing=False):
        self.engine = engine
        self.cache = cache if hasattr(cache,"get_fights") else None
        self.iterations = iterations
        self.writing = writing
        self.index = self.executed = self.reused = 0
        count = len(fields)*len(steps)
        self.windows = ([1]+[min(WINDOW,count-i) for i in range(0,count,WINDOW)])*len(seeds)
        self.keys = [f"probe:{key}:{WINDOW}:{i}" for i in range(len(self.windows))]
        self.saved = self.cache.get_fights(self.keys) if self.cache else {}

    def score(self, request):
        return self.score_many([request])[0]

    def score_many(self, requests):
        key = self.keys[self.index]
        size = self.windows[self.index]
        self.index += 1
        if size!=len(requests):
            raise ValueError("Invalid probe window")
        n = self.iterations
        samples = self.saved.get(key,())
        if len(samples)==size*n and all(map(math.isfinite,samples)):
            self.reused += len(samples)
            return [samples[i:i+n] for i in range(0,len(samples),n)]
        rows = batch(self.engine,requests)
        if len(rows)!=size or any(len(row)!=n or not all(map(math.isfinite,row)) for row in rows):
            raise ValueError("Incomplete paired probe")
        self.executed += size*n
        if self.writing and self.cache:
            self.cache.put_fights({key:[x for row in rows for x in row]})
        return rows
