"""Count actual repeated WoWSims samples, without crediting planner cache hits.

Use one ledger per pinned executable and owner. This is diagnostic only and
never supplies a score to a search. A conflicting sample invalidates the run.
"""
import hashlib
import json
import math
import struct


class Ledger:
    def __init__(self):
        self.seen = {}
        self.reset_counts()

    def reset_counts(self):
        self.requests = self.fights = self.repeated = 0

    def report(self):
        return dict(requests=self.requests, fights=self.fights, repeated=self.repeated)

    def record(self, request, answers):
        opts = request["simOptions"]
        if len(answers) != opts["iterations"] or not all(map(math.isfinite, answers)):
            raise ValueError("Invalid sample stream")
        encounter = request["encounter"]
        seed = int(opts.get("randomSeed", 0))
        if seed <= 0:
            raise ValueError("Unpinned simulation seed")
        if opts.get("useLabeledRands") and not encounter.get("durationVariation") and not encounter.get("useHealth"):
            opts = {k:v for k,v in opts.items() if k not in ("randomSeed","iterations")}
            request = dict(request, simOptions=opts)
        raw = json.dumps(request,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
        key = hashlib.sha256(raw).digest()
        self.requests += 1
        self.fights += len(answers)
        for i, score in enumerate(answers,seed):
            bits = struct.pack("<d",score)
            if (key,i) in self.seen:
                if self.seen[key,i] != bits:
                    raise ValueError("Identical input and seed produced different DPS")
                self.repeated += 1
            self.seen[key,i] = bits
