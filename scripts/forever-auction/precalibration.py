"""Private, resumable raw-stat probes. Market-dependent models stay in the search."""
import hashlib
import json
import math
import threading
import time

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
    def __init__(self, engine, cache, key, fields, seeds, steps, iterations, *, writing=False, bases=None):
        self.bases = bases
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
        # Only unmodified controls use score(). Keep the original window
        # numbering for cancellation, partial replay and the hand perturbations.
        if self.bases is None:
            return self.score_many([request])[0]
        identity = json.dumps(request,sort_keys=True,separators=(",",":"),allow_nan=False)
        if identity in self.bases:
            self.saved[self.keys[self.index]] = self.bases[identity]
        scores = self.score_many([request])[0]
        self.bases[identity] = scores
        return scores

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


class IdleCalibration:
    """One best-effort lease. No extra consumer, persistence or visible search."""
    def __init__(self):
        self.lock = threading.Lock()
        self.current = None
        self.next_start = 0

    def request(self,owner,token,body):
        if (body.get("source")!="market" or not body["budget"] or
                body.get("owned") or body.get("slots") and len(body["slots"])<3):
            return False
        # The two reusable groups depend only on the equipped player and
        # encounter. Auction-specific curves and interaction probes stay cold.
        profile = dict(profile=body["profile"],primary=body["primary"],
                       weapons=not body["slots"] or bool(set(body["slots"]) & {14,15,16}))
        json.dumps(profile,allow_nan=False)
        now = time.monotonic()
        with self.lock:
            lease = self.current
            if lease and now<lease["until"]:
                if lease["owner"]!=owner or lease["body"]!=profile:
                    return False
                if len(lease["tokens"])>=4:
                    return False
                lease["tokens"].add(token)
                return True
            if now<self.next_start:
                return False
            self.current = dict(owner=owner,tokens={token},body=profile,until=now+35)
            return True

    def cancel(self,owner,token):
        with self.lock:
            if self.current and self.current["owner"]==owner:
                self.current["tokens"].discard(token)
                if not self.current["tokens"]:
                    self.current = None

    def take(self):
        with self.lock:
            now = time.monotonic()
            if self.current and self.current["until"]<=now:
                self.current = None
            if self.current:
                # A global cap also protects against rotating guest sessions.
                self.next_start = now+60
            return self.current

    def allowed(self,lease):
        with self.lock:
            return self.current is lease and time.monotonic()<lease["until"]

    def finish(self,lease):
        with self.lock:
            if self.current is lease:
                self.current = None
