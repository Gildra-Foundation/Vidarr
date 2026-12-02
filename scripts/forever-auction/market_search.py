"""Simulate affordable Forever auction gear on an imported WoWSims character."""
import argparse
from copy import deepcopy
import gzip
import hashlib
from itertools import product
import json
import math
from pathlib import Path
import statistics
import time

from auctions import Buyouts, COPPER_PER_GOLD
from player_gear import EMPTY, PlayerGear, SLOTS, Worn
from reference_calibrate import FIELDS, Reference, perturb
from inventory import WOWSIMS
from variants import MarketCatalog


def import_request(document):
    if "raid" in document and "encounter" in document:
        request = deepcopy(document)
    elif "player" in document and "encounter" in document:
        raid = dict(parties=[dict(players=[deepcopy(document["player"])],buffs=document.get("partyBuffs",{}))],
                    buffs=document.get("raidBuffs",{}),debuffs=document.get("debuffs",{}),
                    tanks=document.get("tanks",[]),targetDummies=document.get("targetDummies",0))
        request = dict(raid=raid,encounter=document["encounter"])
    else:
        raise ValueError("Export a WoWSims player with equipment, rotation and encounter")
    request.pop("simOptions",None)
    targets = request["encounter"].get("targets",[])
    if not targets or not 1<=request["encounter"].get("duration",0)<=3600:
        raise ValueError("Expected an encounter with targets and duration")
    for party in request["raid"]["parties"]:
        for p in party.get("players",[]):
            if not p.get("rotation",{}).get("priorityList"):
                raise ValueError("Export the selected APL rotation with its priority list")
    return request


def permitted_market(faction, house_faction):
    if house_faction not in (1,2,3) or house_faction not in (faction,3):
        raise ValueError("The selected auction house is unavailable to this faction")


def domains(player, book, slots, budget, allowed=None):
    result = {s:{player.original[s]} for s in slots}
    catalog = player.catalog
    for v in book.by_item:
        item = catalog.items[v.base]
        positions = [s for s in player.eligible_slots(item) if s in result and (allowed is None or v in allowed[s])]
        if positions and book.quote(v,1)[0]<=budget:
            for s in positions:
                result[s].add(Worn(v.base,v.suffix))
    for own in player.owned:
        for slot in player.eligible_slots(catalog.items[own.base]):
            if slot in result and (allowed is None or own.variant in allowed[slot]):
                result[slot].add(own)
    if 14 in result and any(catalog.items.get(w.base,{}).get("handType")==4 for w in result[14]):
        result.setdefault(15,{player.original[15]}).add(EMPTY)
    return {s:sorted(ids) for s,ids in sorted(result.items())}


WEIGHT_SEEDS = (4010521,4170521)
WEIGHT_STEPS = (4,14)
WEIGHT_ITERATIONS = 48


WEAPON_FIELDS = tuple((name,i) for i,name in enumerate(SLOTS[14:17]))


def weapon_perturb(request,index,step):
    trial = deepcopy(request)
    player = trial["raid"]["parties"][0]["players"][0]
    pseudo = player.setdefault("bonusStats",{}).setdefault("pseudoStats",[])
    # The upstream engine reads indexed pseudo stats for hand DPS, skill and six schools.
    pseudo.extend([0]*(40-len(pseudo)))
    pseudo[index] += step
    return trial


def slopes(scorer, request, progress=None, fields=FIELDS, add=perturb):
    """Measure each raw stat at each step on both seed ranges of this exact player."""
    samples = {}
    ranges = {}
    done = 0
    total = len(fields)*len(WEIGHT_SEEDS)*len(WEIGHT_STEPS)
    for seed in WEIGHT_SEEDS:
        probe = dict(request,simOptions=dict(request["simOptions"],iterations=WEIGHT_ITERATIONS,randomSeed=str(seed)))
        base = scorer.score(probe)
        for _,index in fields:
            for step in WEIGHT_STEPS:
                trial = scorer.score(add(probe,index,step))
                paired = [(b-a)/step for a,b in zip(base,trial,strict=True)]
                key = index,step
                samples.setdefault(key,[]).extend(paired)
                ranges.setdefault(key,[]).append(dict(seed=seed,dpsPerUnit=statistics.mean(paired),
                    standardError=statistics.stdev(paired)/math.sqrt(len(paired))))
                done += 1
                if progress:
                    progress(done,total)
    weights = {}
    details = []
    for name,index in fields:
        for step in WEIGHT_STEPS:
            values = samples[index,step]
            slope = statistics.mean(values)
            weights[index] = weights.get(index,0)+slope/len(WEIGHT_STEPS)
            details.append(dict(stat=name,step=step,dpsPerUnit=slope,pairedFights=len(values),
                standardError=statistics.stdev(values)/math.sqrt(len(values)),ranges=ranges[index,step]))
    return weights,details


def weapon_dps(item):
    scaling = item["scalingOptions"]["0"]
    return scaling.get("unroundedDps",0)


def shortlists(player,book,options,weights,budget,weapon_weights):
    """Seed each slot with high estimated gains, efficient buys, weapons and effects."""
    catalog = player.catalog
    stats_cache = {}
    def score(slot,w):
        if not w.base:
            return 0
        if w.variant not in stats_cache:
            stats_cache[w.variant] = sum(weights.get(i,0)*v for i,v in catalog.raw_stats(w.variant).items())
        raw = stats_cache[w.variant]
        if slot in weapon_weights:
            raw += weapon_weights[slot]*weapon_dps(catalog.items[w.base])
        return raw
    def price(w):
        return 0 if not w.base or w in player.owned else book.quote(w.variant,1)[0]
    def effect(w):
        it = catalog.items.get(w.base,{})
        return bool(it.get("itemEffects") or it.get("setId") or it.get("procRate"))
    ranking = {}
    for slot,items in options.items():
        old = player.original[slot]
        ranked = sorted(items,key=lambda w:(-score(slot,w),price(w),w))
        ranked_value = sorted(items,key=lambda w:(-(score(slot,w)-score(slot,old))/max(price(w),1),price(w),w))
        special = sorted((w for w in items if effect(w)),key=lambda w:(
            -catalog.items[w.base]["scalingOptions"]["0"].get("ilvl",0),price(w),w))
        weapons = sorted((w for w in items if w.base and slot in (14,15,16)),
                         key=lambda w:(-weapon_dps(catalog.items[w.base]),price(w),w))
        ranking[slot] = list(dict.fromkeys([old,*ranked[:5],*ranked_value[:4],*special[:2],*weapons[:3]]))
    return ranking,score


def quick_baskets(player,book,options,weights,budget,limit,weapon_weights=None):
    """Bound the preview, while keeping representatives for both price objectives."""
    choices,score = shortlists(player,book,options,weights,budget,weapon_weights or {})
    original = player.original
    single = []
    beam = [original]
    for slot,values in choices.items():
        expanded = {}
        for gear in dict.fromkeys([original,*beam]):
            for x in values:
                changed = list(gear)
                changed[slot] = x
                if slot==14 and x.base and player.catalog.items[x.base].get("handType")==4:
                    changed[15] = EMPTY
                g = tuple(changed)
                if g in expanded or not player.valid(g):
                    continue
                receipt = player.receipt(g,book,budget)
                if receipt is None:
                    continue
                estimate = sum(score(i,b)-score(i,a) for i,(a,b) in enumerate(zip(original,g,strict=True)) if a!=b)
                expanded[g] = (estimate,receipt[0])
                if gear==original and x!=original[slot]:
                    single.append(g)
        by_dps = sorted(expanded,key=lambda g:(-expanded[g][0],expanded[g][1],g))
        by_value = sorted(expanded,key=lambda g:(-expanded[g][0]/max(expanded[g][1],1),expanded[g][1],g))
        beam = list(dict.fromkeys(x for pair in zip(by_dps[:limit],by_value[:limit]) for x in pair))[:limit]
    # Spread the single swaps over slots before spending the rest on combinations.
    singles_by_slot = {}
    for g in single:
        first = next(i for i in choices if original[i]!=g[i])
        singles_by_slot.setdefault(first,[]).append(g)
    singles = [group[i] for i in range(max((len(v) for v in singles_by_slot.values()),default=0))
               for group in singles_by_slot.values() if i<len(group)]
    reserved = min(len(singles),max(1,limit//3))
    return list(dict.fromkeys([original,*singles[:reserved],*beam,*singles[reserved:]]))[:limit]


def run(scorer,document,catalog,book,house_faction,budget,slots=None,mode="quick",iterations=750,
        limit=72,seed=3241701,allowed=None,publish=None,check_cancel=None,weight_cache=None):
    if mode not in ("quick","full") or type(budget) is not int or budget<0:
        raise ValueError("Invalid search mode or copper budget")
    if type(iterations) is not int or iterations<2 or type(limit) is not int or limit<1:
        raise ValueError("Invalid simulation settings")
    start = time.monotonic()
    request = import_request(document)
    request["simOptions"] = dict(iterations=iterations,randomSeed=str(seed),useLabeledRands=True)
    player = PlayerGear(request,catalog)
    permitted_market(player.faction,house_faction)
    slots = list(range(17)) if slots is None else list(slots)
    if not slots or len(set(slots))!=len(slots) or any(type(s) is not int or not 0<=s<17 for s in slots):
        raise ValueError("Select distinct equipment slots")
    implicit_offhand = 15 not in slots
    options = domains(player,book,slots,budget,allowed)
    domain_size = math.prod(len(v) for v in options.values())
    counts = dict(scored=0,unaffordable=0,incompatible=0)
    status = dict(mode=mode,engine="WoWSims Forever",slots=list(options),marketCounts=dict(book.counts),
                  candidatesPerSlot={SLOTS[s]:len(v) for s,v in options.items()},
                  domainSize=str(domain_size),iterations=iterations,seed=seed,budgetCopper=budget,
                  bestDps=None,bestValue=None,visited=0)
    last_write = 0
    def event(stage,force=False):
        nonlocal last_write
        now = time.monotonic()
        if not force and status.get("stage")==stage and now-last_write<0.7:
            return
        last_write = now
        if check_cancel:
            check_cancel()
        status.update(stage=stage,elapsedSeconds=time.monotonic()-start,**counts)
        if publish:
            publish(status)
    event("profile")
    baseline = player.fight(scorer,player.original)
    base_dps = statistics.mean(baseline)
    status["baselineDps"] = base_dps
    status["bestDps"] = dict(changes=[],lots=[],purchases=[],copper=0,dps=base_dps,gain=0,gainPerGold=None,gainStandardError=0)
    status["engineRevision"] = WOWSIMS
    event("weights")
    # Calibration is independent of auction, budget, slots and ranking seed. Include the
    # complete combat profile and measurement contract in its private cache identity.
    context = dict(request={k:v for k,v in player.request.items() if k!="simOptions"},engine=WOWSIMS,
                   fields=FIELDS,seeds=WEIGHT_SEEDS,steps=WEIGHT_STEPS,iterations=WEIGHT_ITERATIONS,
                   protocol=1)
    digest = hashlib.sha256(json.dumps(context,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    def weight_progress(done,total):
        status.update(weightsDone=done,weightsTotal=total)
        event("weights")
    details = weight_cache.get_weights(digest) if weight_cache else None
    status["weightsReused"] = details is not None
    if details is None:
        weights,details = slopes(scorer,player.request,weight_progress)
        if weight_cache:
            weight_cache.put_weights(digest,details)
    else:
        indices = dict(FIELDS)
        weights = {}
        for row in details:
            index = indices[row["stat"]]
            weights[index] = weights.get(index,0)+row["dpsPerUnit"]/len(WEIGHT_STEPS)
    status["weights"] = details
    status["weightProfile"] = digest
    status["weightFights"] = 0 if status["weightsReused"] else WEIGHT_ITERATIONS*len(WEIGHT_SEEDS)*(1+len(FIELDS)*len(WEIGHT_STEPS))
    weapon_weights = {}
    if any(slot in options for slot in (14,15,16)):
        key = digest+":weapon-dps-v1"
        hand_rows = weight_cache.get_weights(key) if weight_cache else None
        status["weaponWeightsReused"] = hand_rows is not None
        if hand_rows is None:
            event("weaponWeights")
            _,hand_rows = slopes(scorer,player.request,fields=WEAPON_FIELDS,add=weapon_perturb)
            if weight_cache:
                weight_cache.put_weights(key,hand_rows)
        for hand,slot in zip(SLOTS[14:17],(14,15,16),strict=True):
            weapon_weights[slot] = statistics.mean(row["dpsPerUnit"] for row in hand_rows if row["stat"]==hand)
        status["weaponWeights"] = hand_rows
        status["weaponWeightFights"] = 0 if status["weaponWeightsReused"] else WEIGHT_ITERATIONS*len(WEIGHT_SEEDS)*(1+len(WEAPON_FIELDS)*len(WEIGHT_STEPS))
    early = quick_baskets(player,book,options,weights,budget,limit,weapon_weights)
    status["previewCount"] = len(early)
    event("simulate")
    best_dps = best_value = None
    def evaluate(g):
        nonlocal best_dps,best_value
        status["visited"] += 1
        if ((implicit_offhand and g[15] != player.original[15]
             and catalog.items.get(g[14].base,{}).get("handType") != 4) or not player.valid(g)):
            counts["incompatible"] += 1
            return
        receipt = player.receipt(g,book,budget)
        if receipt is None:
            counts["unaffordable"] += 1
            return
        cost,ids = receipt
        samples = baseline if g==player.original else player.fight(scorer,g)
        dps = statistics.mean(samples)
        gain = dps-base_dps
        value = gain*COPPER_PER_GOLD/cost if cost>0 and gain>0 else None
        dk = -dps,cost,g
        vk = (-value,-dps,cost,g) if value is not None else None
        counts["scored"] += 1
        if (best_dps is not None and dk>=best_dps) and (vk is None or (best_value is not None and vk>=best_value)):
            return
        changes = [dict(slot=SLOTS[i],item=w.proto(),name=catalog.name(w.variant) if w.base else None)
                   for i,w in enumerate(g) if w!=player.original[i]]
        paired = [b-a for a,b in zip(baseline,samples,strict=True)]
        purchased = []
        for worn in sorted(set(g)):
            if worn.base and g.count(worn)>player.owned[worn]:
                wanted = set(ids)
                purchased.extend(dict(id=lot.id,name=catalog.name(worn.variant),copper=lot.copper,quantity=lot.quantity)
                                 for lot in book.by_item[worn.variant] if lot.id in wanted)
        row = dict(changes=changes,lots=ids,purchases=purchased,copper=cost,dps=dps,gain=gain,gainPerGold=value,
                   gainStandardError=statistics.stdev(paired)/math.sqrt(iterations))
        if best_dps is None or dk<best_dps:
            best_dps,status["bestDps"] = dk,row
        if vk is not None and (best_value is None or vk<best_value):
            best_value,status["bestValue"] = vk,row
        event("simulate",force=True)
    for g in early:
        evaluate(g)
        event("simulate")
    if mode=="full":
        seen = set(early)
        for picks in product(*options.values()):
            g = list(player.original)
            for s,w in zip(options,picks,strict=True):
                g[s] = w
            gear = tuple(g)
            if gear not in seen:
                evaluate(gear)
                event("simulate")
    status["domainExhausted"] = status["visited"]==domain_size
    status["simulationFights"] = counts["scored"]*iterations
    event("done")
    return status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("bundle","database","snapshot","profile"):
        parser.add_argument(key,type=Path)
    parser.add_argument("--budget-gold",required=True,type=int)
    parser.add_argument("--house-faction",required=True,choices=(1,2,3),type=int)
    parser.add_argument("--mode",choices=("quick","full"),default="quick")
    parser.add_argument("--slots",nargs="+",choices=SLOTS)
    args = parser.parse_args()
    catalog = MarketCatalog.load(args.database)
    with gzip.open(args.snapshot) as f:
        snapshot = json.load(f)
    book=Buyouts(snapshot["auctions"],catalog.resolve)
    with Reference(args.bundle/"score") as engine:
        result=run(engine,json.loads(args.profile.read_bytes()),catalog,book,args.house_faction,
                   args.budget_gold*COPPER_PER_GOLD,[SLOTS.index(s) for s in args.slots] if args.slots else None,args.mode)
    print(json.dumps(dict(result,marketUpdated=snapshot["updated"]),allow_nan=False))


if __name__ == "__main__":
    main()
