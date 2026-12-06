"""Use paired samples of repeated swaps to rank a large quick preview."""
from collections import Counter
from itertools import zip_longest
import math
import statistics

from combat_batches import WINDOW


def groups(player, gear):
    """Keep moves across paired slots and changes to set bonuses together."""
    changes = {}
    sets = set()
    for slot,(old,new) in enumerate(zip(player.original,gear,strict=True)):
        if old==new:
            continue
        key = slot-1 if slot in (11,13,15) else slot
        changes.setdefault(key,[]).append((slot,new))
        for item in (old,new):
            record = player.catalog.items.get(item.base,{})
            if record.get("setId") or record.get("setName"):
                sets.add(key)
    if len(sets)>1:
        changes["set"] = [row for k in sorted(sets) for row in changes.pop(k)]
    return tuple(map(tuple,changes.values()))


def calibrate(player,book,budget,pool,estimate,measure,baseline,limit):
    """Measure at most one short round per recurring group, never an invalid partial buy."""
    frequency = Counter()
    for gear in pool:
        parts = groups(player,gear)
        if len(parts)>1:
            frequency.update(parts)
    probes = {}
    for part,count in frequency.most_common():
        if count<2 or len(probes)>=limit:
            break
        gear = list(player.original)
        for slot,item in part:
            gear[slot] = item
        gear = tuple(gear)
        if player.valid(gear) and player.receipt(gear,book,budget) is not None:
            probes[part] = gear
    if not probes:
        return None
    # Use the same seed and iteration count as the quick first round. Battles
    # reuses these samples if this exact purchase is also a standalone pick.
    samples = measure(list(probes.values()),32)
    offsets = {}
    for (part,gear),values in zip(probes.items(),samples,strict=True):
        paired = [x-y for x,y in zip(values,baseline[:32],strict=True)]
        residual = statistics.mean(paired)-estimate(gear)
        if abs(residual)>2*statistics.stdev(paired)/math.sqrt(len(paired)):
            offsets[part] = residual
    if not offsets:
        return None

    def correction(gear):
        # Retain the joint model's interaction term, replacing each measured
        # group's standalone contribution once. Never use this as a DPS bound.
        return sum(offsets.get(part,0) for part in groups(player,gear))
    return correction


def prioritize(player,book,budget,pool,estimate,limit):
    """Keep slot coverage, then interleave predicted DPS and positive gain per gold."""
    scores = {}
    singles = []
    for gear in pool:
        if gear==player.original:
            continue
        scores[gear] = estimate(gear),player.receipt(gear,book,budget)[0]
        if len(groups(player,gear))==1:
            singles.append(gear)
    dps = sorted(scores,key=lambda g:(-scores[g][0],scores[g][1],g))
    value = sorted((g for g,(gain,cost) in scores.items() if gain>0 and cost),
                   key=lambda g:(-scores[g][0]/scores[g][1],-scores[g][0],scores[g][1],g))
    order = (g for pair in zip_longest(dps,value) for g in pair if g is not None)
    return list(dict.fromkeys([player.original,*singles[:limit//3],*order]))


def refine(player,book,budget,pool,estimate,battles,baseline,limit,progress,*,full_iterations=None):
    def probe(gears,n):
        samples = []
        for start in range(0,len(gears),WINDOW):
            progress()
            # In full mode these purchases must be measured completely anyway.
            # Reuse their deterministic prefix for the quick-mode comparison.
            measured = battles.measure(gears[start:start+WINDOW],full_iterations or n)
            samples.extend(row[:n] for row in measured)
        return samples

    correction = calibrate(player,book,budget,pool,estimate,probe,baseline,min(24,limit//3))
    if not correction:
        return pool
    return prioritize(player,book,budget,pool,lambda g:estimate(g)+correction(g),limit)
