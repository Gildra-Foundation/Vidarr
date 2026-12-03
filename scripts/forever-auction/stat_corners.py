"""Profile-specific stat ranges and estimates for the Forever auction preview."""
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
import hashlib
from itertools import product
import json
import math
import statistics

from combat_batches import batch
from reference_calibrate import FIELDS, perturb

CORNER_SEED = 5691873
CORNER_FIGHTS = 96
MARGIN = .001
NAMES = {i:name for name,i in FIELDS}


def plain(catalog, worn):
    if not worn.base:
        return True
    item = catalog.items[worn.base]
    return not (worn.enchant or any(item.get(k) for k in (
        "itemEffects","procRate","setId","setName","areaTypes","mobTypes","pseudoStats",
        "weaponSkills","creatureFamilies")) or
        set(item["scalingOptions"]["0"])-{"ilvl","stats","randPropPoints"} or
        set(catalog.suffixes.get(worn.suffix,{}))-{"id","name","stats"})


def ranges(player, options, weights):
    """Outer box for total stat changes. Never enumerate the Cartesian gear space."""
    lower,upper = Counter(),Counter()
    for slot,items in options.items():
        if slot >= 14:
            continue
        old = player.original[slot]
        base = player.catalog.raw_stats(old.variant) if old.base else {}
        lo,hi = dict(base),dict(base)
        for w in items:
            if w == old or not plain(player.catalog,w):
                continue
            stats = player.catalog.raw_stats(w.variant) if w.base else {}
            for i in lo.keys() | stats.keys():
                v = stats.get(i,0)
                lo[i] = min(lo.get(i,0),v)
                hi[i] = max(hi.get(i,0),v)
        lower.update({i:v-base.get(i,0) for i,v in lo.items()})
        upper.update({i:v-base.get(i,0) for i,v in hi.items()})
    impact = lambda i: abs(weights[i])*(upper[i]-lower[i])
    axes = sorted((i for i in weights if lower[i]<upper[i]),key=lambda i:(-impact(i),i))
    if not axes or not impact(axes[0]):
        return ()
    return tuple((i,lower[i],upper[i]) for i in axes[:3])


@dataclass(frozen=True)
class Corners:
    axes: tuple
    means: tuple

    def adjusted(self, weights):
        # Least-squares slopes on the balanced factorial design. Each coefficient
        # averages matched high-minus-low contrasts over the other coordinates.
        out = weights.copy()
        for j,(i,lo,hi) in enumerate(self.axes):
            stride = 1 << (len(self.axes)-1-j)
            out[i] = statistics.mean(self.means[k+stride]-v for k,v in enumerate(self.means)
                                     if not k & stride)/(hi-lo)
        return out

    def interpolate(self, delta):
        """Use the same probes to detect disagreements caused by interactions."""
        values = self.means
        for i,lo,hi in reversed(self.axes):
            x = delta.get(i,0)
            if not lo <= x <= hi:
                return None
            fraction = (x-lo)/(hi-lo)
            values = tuple(a+(b-a)*fraction for a,b in zip(values[::2],values[1::2],strict=True))
        return values[0]


def calibrate(scorer, request, axes, profile, cache, progress):
    points = list(product(*[(lo,hi) for _,lo,hi in axes]))
    contract = [profile,axes,CORNER_SEED,CORNER_FIGHTS]
    key = "corners-v1:"+hashlib.sha256(json.dumps(contract,separators=(",",":")).encode()).hexdigest()
    means = cache.get_weights(key) if cache else None
    reused = means is not None
    if not reused:
        trials = []
        for point in points:
            probe = dict(request,simOptions=dict(request["simOptions"],iterations=CORNER_FIGHTS,
                                                 randomSeed=str(CORNER_SEED)))
            for (i,_,_),amount in zip(axes,point,strict=True):
                if amount:
                    probe = perturb(probe,i,amount)
            trials.append(probe)
        means = []
        for start in range(0,len(trials),2):
            progress(start,len(points))
            means.extend(statistics.mean(scores) for scores in batch(scorer,trials[start:start+2]))
        if len(means)!=len(points) or not all(map(math.isfinite,means)):
            raise ValueError("Incomplete stat calibration")
        if cache:
            cache.put_weights(key,means)
    progress(len(points),len(points))
    return Corners(axes,tuple(means)),key,reused


def interactions(player, model, fitted):
    """Replace the fitted linear contribution once per basket, not once per item."""
    origin = model.interpolate({})

    @lru_cache(maxsize=None)
    def values(worn):
        stats = player.catalog.raw_stats(worn.variant) if worn.base else {}
        return {i:stats.get(i,0) for i,_,_ in model.axes}

    def correction(changes):
        delta = Counter()
        for slot,item in changes:
            if slot < 14:
                delta.subtract(values(player.original[slot]))
                delta.update(values(item))
        joint = model.interpolate(delta)
        if joint is None:
            return 0
        return joint-origin-sum(fitted[i]*v for i,v in delta.items())
    return correction


def screen(player, book, budget, candidates, weights, model, baseline, limit):
    """Keep uncertain buys and both objectives. These estimates are not DPS proofs."""
    adjusted = model.adjusted(weights)
    selected = {i for i,_,_ in model.axes}
    origin = model.interpolate({})
    margin = abs(baseline)*MARGIN
    bounds = {}
    protected = []
    for gear in candidates:
        if gear == player.original:
            continue
        delta = Counter()
        for slot,(old,new) in enumerate(zip(player.original,gear,strict=True)):
            if old == new:
                continue
            if slot>=14 or not plain(player.catalog,old) or not plain(player.catalog,new):
                protected.append(gear)
                break
            if old.base:
                delta.subtract(player.catalog.raw_stats(old.variant))
            if new.base:
                delta.update(player.catalog.raw_stats(new.variant))
        else:
            joint = model.interpolate(delta)
            if joint is None or any(v and (i not in weights or weights[i]<0 or adjusted[i]<0)
                                    for i,v in delta.items()):
                protected.append(gear)
                continue
            raw = sum(weights[i]*v for i,v in delta.items() if v)
            fitted = sum(adjusted[i]*v for i,v in delta.items() if v)
            mixed = joint-origin+sum(weights[i]*v for i,v in delta.items() if v and i not in selected)
            price = player.receipt(gear,book,budget)[0]
            bounds[gear] = (min(raw,fitted,mixed)-margin,max(raw,fitted,mixed)+margin,price)
    best = max([0]+[lo for lo,_,_ in bounds.values()])
    value = max([0]+[lo/cost for lo,_,cost in bounds.values() if cost])
    viable = {gear for gear,(_,hi,cost) in bounds.items()
              if hi>=best or (cost and hi>0 and hi>=value*cost)}
    # Reserve representatives for both objectives before applying the quick cap.
    leaders = []
    if viable:
        leaders.append(min(viable,key=lambda g:(-bounds[g][1],bounds[g][2],g)))
        paid = [g for g in viable if bounds[g][2] and bounds[g][1]>0]
        if paid:
            leaders.append(min(paid,key=lambda g:(-bounds[g][1]/bounds[g][2],bounds[g][2],g)))
    keep = viable.union(protected)
    ordered = dict.fromkeys([player.original,*leaders,*(g for g in candidates if g in keep)])
    return list(ordered)[:limit],len(bounds)-len(viable)
