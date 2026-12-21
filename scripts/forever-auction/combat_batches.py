"""Two independent WoWSims streams, bounded batches and private replay of fight samples."""
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from copy import deepcopy
import hashlib
import json
import math
import statistics

from combat_policy import bind_trinkets
from neck_equivalence import allowed, canonical_neck
from reference_calibrate import Reference, fork_player

WINDOW = 12


class CombatPool:
    def __init__(self, binary):
        self.binary = binary

    def __enter__(self):
        with ExitStack() as stack:
            self.engines = [stack.enter_context(Reference(self.binary)) for _ in range(2)]
            self.threads = stack.enter_context(ThreadPoolExecutor(max_workers=2))
            self.stack = stack.pop_all()
        return self

    def __exit__(self, *exc):
        self.stack.__exit__(*exc)

    def score(self, request):
        return self.engines[0].score(request)

    def score_many(self, requests):
        # Each persistent Go process owns its stdin/stdout pair. Only one outstanding
        # line per pipe, as a single 750-sample answer can fill the entire pipe.
        def lane(engine, jobs):
            return [engine.score(req) for req in jobs]
        futures = [self.threads.submit(lane,engine,requests[i::2]) for i,engine in enumerate(self.engines)]
        results = [None]*len(requests)
        for i,future in enumerate(futures):
            results[i::2] = future.result()
        return results


def batch(scorer, requests):
    if hasattr(scorer,"score_many"):
        return scorer.score_many(requests)
    return [scorer.score(r) for r in requests]


def canonical(gear,catalog):
    # Only naked passive rings. Never permute trinkets, weapons, set bonuses,
    # conditional stats, activated effects, or effects carried by a suffix.
    if gear[10] <= gear[11]:
        return gear
    for ring in gear[10:12]:
        if not ring.base:
            continue
        item = catalog.items[ring.base]
        scaling = item.get("scalingOptions",{}).get("0",{})
        suffix = catalog.suffixes.get(ring.suffix,{})
        if (ring.enchant or item.get("type")!=11 or
            any(item.get(k) for k in ("itemEffects","setId","setName","procRate","weaponSkills","pseudoStats","mobTypes","areaTypes")) or
            set(scaling)-{"ilvl","stats","randPropPoints"} or set(suffix)-{"id","name","stats"}):
            return gear
    return gear[:10]+(gear[11],gear[10])+gear[12:]


class Battles:
    def __init__(self,scorer,player,cache,counts,native=None):
        self.native = native
        self.scorer,self.player,self.counts = scorer,player,counts
        self.cache = cache if hasattr(cache,"get_fights") else None
        self.local = OrderedDict()
        self.prefixes = {}
        options = player.request["simOptions"]
        fight = player.request["encounter"]
        # WoWSims reseeds fight i with randomSeed + i. Restrict continuation
        # to fixed-length, labeled streams for this profile's primary encounter.
        self.continue_rounds = (
            isinstance(scorer, CombatPool) and options["iterations"] > 100
            and not fight.get("durationVariation") and not fight.get("useHealth")
            and options.get("useLabeledRands") and int(options["randomSeed"]) > 0
        )
        # measure replaces the entire item vector. Keep all other combat
        # inputs, and hash the actual target equipment separately below.
        context, actor = fork_player(player.request)
        actor["equipment"] = dict(actor["equipment"], items=[])
        self.share_necks = isinstance(scorer, CombatPool) and allowed(getattr(scorer, "binary", None), actor)
        self.profile = hashlib.sha256(json.dumps(context,sort_keys=True,separators=(",",":")).encode()).digest()

    def measure(self, gears, iterations, encounter=None):
        progressive = self.continue_rounds and encounter is None
        unique = {}
        keys = []
        normalized_gears = (self.native.canonical(gears) if self.native else
                            [canonical(gear,self.player.catalog) for gear in gears])
        by_key = {}
        for gear,normalized in zip(gears,normalized_gears,strict=True):
            if self.share_necks:
                normalized = canonical_neck(normalized)
            data = [iterations,encounter,[x.proto() for x in normalized]]
            key = hashlib.sha256(self.profile+json.dumps(data,sort_keys=True,separators=(",",":")).encode()).hexdigest()
            keys.append(key)
            unique.setdefault(key,gear)
            by_key[key] = normalized
        ready = {k:self.local[k] for k in unique if k in self.local}
        if self.cache:
            ready.update(self.cache.get_fights([k for k in unique if k not in ready]))
        missing = [k for k in unique if k not in ready]
        requests = []
        prefixes = {}
        for key in missing:
            req, actor = fork_player(self.player.request)
            req["simOptions"] = req["simOptions"].copy()
            prefix = self.prefixes.get(by_key[key], ()) if progressive else ()
            offset = len(prefix) if len(prefix) < iterations else 0
            if offset:
                prefixes[key] = prefix
                req["simOptions"]["randomSeed"] = str(int(req["simOptions"]["randomSeed"])+offset)
            req["simOptions"]["iterations"] = iterations-offset
            actor["equipment"] = dict(actor["equipment"], items=[x.proto() for x in unique[key]])
            bind_trinkets(actor)
            if encounter is not None:
                req["encounter"] = deepcopy(encounter)
            requests.append(req)
        if requests:
            # For an odd batch the last loadout otherwise occupies one stream
            # alone. Keep the same seed sequence, including any screening offset.
            split = progressive and len(requests)%2 and requests[-1]["simOptions"]["iterations"]>=200
            if split:
                first=requests[-1]["simOptions"]
                second=first.copy()
                first["iterations"]//=2
                second["iterations"]-=first["iterations"]
                second["randomSeed"]=str(int(first["randomSeed"])+first["iterations"])
                requests.append(dict(requests[-1],simOptions=second))
            results = batch(self.scorer,requests)
            if split:
                results[-2:]=[results[-2]+results[-1]]
            samples = dict(zip(missing,results,strict=True))
            for key, prefix in prefixes.items():
                samples[key] = prefix + samples[key]
            if self.cache:
                self.cache.put_fights(samples)
            ready.update(samples)
            self.counts["batches"] += 1
        if progressive and iterations in (32,100):
            for key in unique:
                self.prefixes[by_key[key]] = ready[key]
        self.counts["simulationFights"] += len(missing)*iterations-sum(map(len,prefixes.values()))
        self.counts["cacheHits"] += len(keys)-len(missing)
        self.local.update(ready)
        while len(self.local)>512:
            self.local.popitem(last=False)
        return [ready[k] for k in keys]


def survivors(candidates, samples, baseline):
    """Quick mode only. Protect both objectives using paired, one-sided margins."""
    bounds = []
    for (_, (price,_)), values in zip(candidates,samples,strict=True):
        delta = [a-b for a,b in zip(values,baseline[:len(values)],strict=True)]
        gain = statistics.mean(delta)
        radius = 3*max(statistics.stdev(delta),abs(statistics.mean(values))*.1)/math.sqrt(len(values))
        bounds.append((gain-radius,gain+radius,price))
    best = max([0]+[low for low,_,_ in bounds])
    value = max([0]+[low/cost for low,_,cost in bounds if cost])
    return [row for row,(_,high,cost) in zip(candidates,bounds,strict=True)
            if high>=best or (cost and high>=value*cost)]
