"""Simulate affordable Forever auction gear on an imported WoWSims character."""
import argparse
from array import array
from contextlib import nullcontext
from collections import Counter
from copy import deepcopy
from functools import lru_cache
from itertools import product, zip_longest
import gzip
import hashlib
from combat_batches import Battles, CombatPool, WINDOW, batch, survivors
from encounters import apply
import gear_core
import stat_corners
import stat_curves
import swap_calibration
import json
import math
from pathlib import Path
import statistics
import time

from auctions import Buyouts, COPPER_PER_GOLD
from player_gear import EMPTY, PlayerGear, SLOTS, Worn
from reference_calibrate import FIELDS, fork_player, perturb
from loot_sources import changes_for
from inventory import WOWSIMS
from precalibration import Probes, weight_key
import raid_engine
from variants import MarketCatalog


def import_request(document):
    if "raid" in document and "encounter" in document:
        request = deepcopy(document)
    elif "player" in document and "encounter" in document:
        raid = dict(parties=[dict(players=[deepcopy(document["player"])],buffs=document.get("partyBuffs",{}))],
                    buffs=deepcopy(document.get("raidBuffs",{})),debuffs=document.get("debuffs",{}),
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
    for v in dict.fromkeys((*book.by_item,*book.drops)):
        item = catalog.items[v.base]
        positions = [s for s in player.eligible_slots(item) if s in result and (allowed is None or v in allowed[s])]
        if positions and book.quote(v,1)[0]<=budget:
            for s in positions:
                result[s].add(Worn(v.base,v.suffix))
    for own in player.owned:
        for slot in player.eligible_slots(catalog.items[own.base]):
            if slot in result and (allowed is None or own.variant in allowed[slot]):
                result[slot].add(own)
    if 14 in result and 15 in result and any(catalog.items.get(w.base,{}).get("handType")==4 for w in result[14]):
        result.setdefault(15,{player.original[15]}).add(EMPTY)
    if hasattr(book,"improvements"):
        book.improvements.expand(player,result,budget)
    return {s:sorted(ids) for s,ids in sorted(result.items())}


WEIGHT_SEEDS = (4010521,4170521)
WEIGHT_STEPS = (4,14)
WEIGHT_ITERATIONS = 48


WEAPON_FIELDS = tuple((name,i) for i,name in enumerate(SLOTS[14:17]))


def weapon_perturb(request,index,step):
    trial, player = fork_player(request)
    bonus = player["bonusStats"] = player.get("bonusStats", {}).copy()
    pseudo = bonus["pseudoStats"] = list(bonus.get("pseudoStats", ()))
    # The upstream engine reads indexed pseudo stats for hand DPS, skill and six schools.
    pseudo.extend([0]*(40-len(pseudo)))
    pseudo[index] += step
    return trial


def ranking_fields(player, options):
    # Include equipped instances, enchants, suffixes and all legal alternatives.
    # An absent stat contributes zero to every linear score and every delta.
    indices = {index for items in options.values() for worn in items
               for index, value in player.ranking_stats(worn).items() if value}
    return [field for field in FIELDS if field[1] in indices]


def slopes(scorer, request, progress=None, fields=FIELDS, add=perturb, *, with_errors=False):
    """Measure each raw stat at each step on both seed ranges of this exact player."""
    raw = array("d") if gear_core.library() else None
    samples = {}
    ranges = {}
    done = 0
    total = len(fields)*len(WEIGHT_SEEDS)*len(WEIGHT_STEPS)
    for seed in WEIGHT_SEEDS:
        probe = dict(request,simOptions=dict(request["simOptions"],iterations=WEIGHT_ITERATIONS,randomSeed=str(seed)))
        base = scorer.score(probe)
        if raw is not None:
            raw.extend(base)
        probes = [(index,step) for _,index in fields for step in WEIGHT_STEPS]
        for start in range(0,len(probes),WINDOW):
            group = probes[start:start+WINDOW]
            trials = batch(scorer,[add(probe,index,step) for index,step in group])
            for (index,step),trial in zip(group,trials,strict=True):
                if raw is not None:
                    if len(base)!=WEIGHT_ITERATIONS or len(trial)!=len(base):
                        raise ValueError("Incomplete paired probe")
                    raw.extend(trial)
                else:
                    paired = [(b-a)/step for a,b in zip(base,trial,strict=True)]
                    key = index,step
                    samples.setdefault(key,[]).extend(paired)
                    ranges.setdefault(key,[]).append(dict(seed=seed,dpsPerUnit=statistics.mean(paired),
                        standardError=statistics.stdev(paired)/math.sqrt(len(paired))))
                done += 1
                if progress:
                    progress(done,total)
    if raw is not None:
        result = gear_core.slopes(raw, fields, WEIGHT_STEPS, WEIGHT_SEEDS, WEIGHT_ITERATIONS, add is weapon_perturb)
        return result if with_errors else result[:2]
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


def item_score(player,weights,weapon_weights):
    catalog = player.catalog
    @lru_cache(maxsize=None)
    def stat_score(w):
        return sum(weights.get(i,0)*v for i,v in player.ranking_stats(w).items())

    @lru_cache(maxsize=None)
    def score(slot,w):
        if not w.base:
            return 0
        raw = stat_score(w)
        if slot in weapon_weights:
            raw += weapon_weights[slot]*weapon_dps(catalog.items[w.base])
        return raw
    return score


def basket_estimator(player,score,correction):
    def estimate(gear):
        changes = [(i,w) for i,w in enumerate(gear) if w!=player.original[i]]
        linear = sum(score(i,w)-score(i,player.original[i]) for i,w in changes)
        return linear+correction(changes) if correction else linear
    return estimate


def shortlists(player,book,options,weights,budget,weapon_weights,correction=None):
    """Seed each slot with high estimated gains, efficient buys, weapons and effects."""
    catalog = player.catalog
    score = item_score(player,weights,weapon_weights)
    @lru_cache(maxsize=None)
    def price(w):
        if not w.base or w in player.owned:
            return 0
        if hasattr(book,"improvements"):
            receipt = book.improvements.payment(player,[w],book,budget)
            return receipt[0] if receipt else budget+1
        return book.quote(w.variant,1)[0]
    def effect(w):
        it = catalog.items.get(w.base,{})
        return bool(it.get("itemEffects") or it.get("setId") or it.get("procRate"))
    ranking = {}
    for slot,items in options.items():
        old = player.original[slot]
        @lru_cache(maxsize=None)
        def gain(w):
            value = score(slot,w)-score(slot,old)
            return value+correction(((slot,w),)) if correction else value
        ranked = sorted(items,key=lambda w:(-gain(w),price(w),w))
        # No-buyout swaps compete for DPS, never for a paid efficiency slot.
        free = [w for w in ranked if not price(w) and w!=old]
        ranked_value = sorted((w for w in items if 0<price(w)<=budget and gain(w)>0),
                              key=lambda w:(-gain(w)/price(w),-gain(w),price(w),w))
        special = sorted((w for w in items if effect(w)),key=lambda w:(
            -catalog.items[w.base]["scalingOptions"]["0"].get("ilvl",0),price(w),w))
        weapons = sorted((w for w in items if w.base and slot in (14,15,16)),
                         key=lambda w:(-weapon_dps(catalog.items[w.base]),price(w),w))
        ranking[slot] = list(dict.fromkeys([old,*ranked[:5],*ranked_value[:4],*free[:4],*special[:2],*weapons[:3]]))
    return ranking,score


def quick_baskets(player,book,options,weights,budget,limit,weapon_weights=None,model=None):
    """Bound the preview, while keeping representatives for both price objectives."""
    correction = stat_corners.interactions(player,model,weights) if model else None
    choices,score = shortlists(player,book,options,weights,budget,weapon_weights or {},correction)
    estimate = basket_estimator(player,score,correction)
    original = player.original
    single = []
    beam = [original]
    for slot,values in choices.items():
        expanded = {}
        for gear in dict.fromkeys([original,*beam]):
            for x in values:
                changed = list(gear)
                changed[slot] = x
                # The preview must stay inside the same selected slots as
                # exhaustive enumeration. Only a selected off-hand may clear.
                if (slot==14 and x.base and EMPTY in options.get(15, ())
                        and player.catalog.items[x.base].get("handType")==4):
                    changed[15] = EMPTY
                g = tuple(changed)
                if g in expanded or not player.valid(g):
                    continue
                receipt = player.receipt(g,book,budget)
                if receipt is None:
                    continue
                expanded[g] = (estimate(g),receipt[0])
                if gear==original and x!=original[slot]:
                    single.append(g)
        by_dps = sorted(expanded,key=lambda g:(-expanded[g][0],expanded[g][1],g))
        by_value = sorted((g for g,(gain,cost) in expanded.items() if cost and gain>0),
                          key=lambda g:(-expanded[g][0]/expanded[g][1],-expanded[g][0],expanded[g][1],g))
        # A free prefix can become the most efficient paid build in a later slot.
        free = [g for g in by_dps if not expanded[g][1] and g!=original]
        order = zip_longest(by_dps[:limit],by_value[:limit],free[:4])
        beam = list(dict.fromkeys(x for group in order for x in group if x is not None))[:limit]
    # Spread the single swaps over slots before spending the rest on combinations.
    singles_by_slot = {}
    for g in single:
        first = next(i for i in choices if original[i]!=g[i])
        singles_by_slot.setdefault(first,[]).append(g)
    singles = [group[i] for i in range(max((len(v) for v in singles_by_slot.values()),default=0))
               for group in singles_by_slot.values() if i<len(group)]
    reserved = min(len(singles),max(1,limit//3))
    return list(dict.fromkeys([original,*singles[:reserved],*beam,*singles[reserved:]]))[:limit]


def free_finalists(rows, scores, budget, domain_size, fights=100):
    # Only wide zero-cost searches have a single objective. Rank complete
    # outfits after the paired screen, never individual items or profiles.
    limit = 24 if fights == 32 else 8
    if budget or domain_size <= 72 or len(rows) <= limit:
        return rows
    return sorted(rows, key=lambda row: -statistics.mean(scores[row[0]][:fights]))[:limit]


def combat_player(document,catalog,primary,iterations,seed):
    request = import_request(document)
    request["encounter"] = apply(request["encounter"],primary)
    request["simOptions"] = dict(iterations=iterations,randomSeed=str(seed),useLabeledRands=True)
    return request,PlayerGear(request,catalog)


def calibration_key(player,fields):
    return weight_key(player.request,getattr(player.catalog,"engine_revision",WOWSIMS),fields,
                      WEIGHT_SEEDS,WEIGHT_STEPS,WEIGHT_ITERATIONS)


def probe_engine(scorer,cache,key,fields,*,writing=False,bases=None):
    return Probes(scorer,cache,key,fields,WEIGHT_SEEDS,WEIGHT_STEPS,WEIGHT_ITERATIONS,writing=writing,bases=bases)


def precalculate(scorer,document,catalog,primary,cache,weapons):
    """No lots, inferred price ranges, ranking or user-visible job."""
    _,player = combat_player(document,catalog,primary,750,3241701)
    digest = calibration_key(player,FIELDS)
    groups = [(digest,FIELDS,perturb)]
    if weapons:
        groups.append((digest+":weapon-dps-v1",WEAPON_FIELDS,weapon_perturb))
    executed = 0
    bases = {}
    for key,fields,add in groups:
        if cache.get_weights(key) is None:
            measured = probe_engine(scorer,cache,key,fields,writing=True,bases=bases)
            _,details = slopes(measured,player.request,fields=fields,add=add)
            cache.put_weights(key,details)
            executed += measured.executed
    return executed


def run(scorer,document,catalog,book,house_faction,budget,slots=None,mode="quick",iterations=750,
        limit=72,seed=3241701,allowed=None,publish=None,check_cancel=None,weight_cache=None,
        primary=None,comparisons=(),resume=None,set_bundle=None,direct_small=False):
    if mode not in ("quick","full") or type(budget) is not int or budget<0:
        raise ValueError("Invalid search mode or copper budget")
    if type(iterations) is not int or iterations<2 or type(limit) is not int or limit<1:
        raise ValueError("Invalid simulation settings")
    start = time.monotonic()
    request,player = combat_player(document,catalog,primary,iterations,seed)
    player.owned.update(Worn.from_item(x) for x in getattr(book,"inventory",()))
    permitted_market(player.faction,house_faction)
    slots = list(range(17)) if slots is None else list(slots)
    if not slots or len(set(slots))!=len(slots) or any(type(s) is not int or not 0<=s<17 for s in slots):
        raise ValueError("Select distinct equipment slots")
    job = gear_core.prepare(player,book,slots,budget,allowed) if gear_core.library() else nullcontext()
    with job as native:
        options = native.options if native else domains(player,book,slots,budget,allowed)
        return _search(scorer, document, request, player, book, budget, native, options, start, mode,
                       iterations, limit, seed, publish, check_cancel, weight_cache, primary,
                       comparisons, resume, set_bundle, direct_small)


def _search(scorer, document, request, player, book, budget, native, options, start, mode,
            iterations, limit, seed, publish, check_cancel, weight_cache, primary,
            comparisons, resume, set_bundle, direct_small):
    catalog = player.catalog
    fixed_slots = [(i, w) for i, w in enumerate(player.original) if i not in options]
    def in_scope(gear):
        return all(gear[i] == worn for i, worn in fixed_slots)
    domain_size = native.size if native else math.prod(len(v) for v in options.values())
    counts = dict(scored=0,unaffordable=0,incompatible=0,cut32=0,cut100=0,batches=0,cacheHits=0,simulationFights=0)
    status = dict(mode=mode,engine="WoWSims Forever",slots=list(options),marketCounts=dict(book.counts),
                  candidatesPerSlot={SLOTS[s]:len(v) for s,v in options.items()},
                  domainSize=str(domain_size),iterations=iterations,seed=seed,budgetCopper=budget,
                  bestDps=None,bestValue=None,visited=0,primary=primary,comparisonCount=len(comparisons))
    last_write = 0
    def event(stage,force=False):
        nonlocal last_write
        now = time.monotonic()
        if not force and status.get("stage")==stage and now-last_write<0.7:
            return
        last_write = now
        if check_cancel:
            check_cancel()
        status.update(stage=stage,elapsedSeconds=(resume or {}).get("elapsedSeconds",0)+time.monotonic()-start,**counts)
        if publish and (not resume or stage in ("simulate","compare","sets","done")):
            publish(status)
    event("profile")
    battles = Battles(scorer,player,weight_cache,counts,native)
    baseline = battles.measure([player.original],iterations)[0]
    mean = gear_core.mean if native else statistics.mean
    base_dps = mean(baseline)
    status["baselineDps"] = base_dps
    if len(baseline)>1:
        status["baselineSE"] = statistics.stdev(baseline)/math.sqrt(len(baseline))
    status["rotationEncounter"] = primary or dict(scenario="profile",fightLengthSeconds=request["encounter"]["duration"],
                                                  targets=len(request["encounter"]["targets"]))
    status["bestDps"] = dict(changes=[],lots=[],purchases=[],copper=0,dps=base_dps,gain=0,gainPerGold=None,gainStandardError=0)
    status["engineRevision"] = getattr(catalog, "engine_revision", WOWSIMS)
    def fingerprint(value):
        return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    status["profileKey"] = fingerprint(request["raid"])
    status["scenarioKey"] = fingerprint(request["encounter"])
    fields = FIELDS
    if budget == 0 and domain_size > 72:
        fields = [f for f in FIELDS if f[1] in native.fields] if native else ranking_fields(player,options)
    digest = calibration_key(player,fields)
    model = None
    status.update(cornerFights=0,cornerProfile=None,curveProfile=None,curveFights=0,previewScreened=0)
    # When every combination fits, no model is needed to choose the shortlist.
    # Preserve the preview order of paused jobs, including pre-optimization jobs.
    direct = direct_small and domain_size<=limit and (resume is None or resume.get("directSearch",False))
    status.update(weightProfile=digest,directSearch=direct,weightFights=0)
    if not direct:
        event("weights")
        def weight_progress(done,total):
            status.update(weightsDone=done,weightsTotal=total)
            event("weights")
        details = weight_cache.get_weights(digest) if weight_cache else None
        status["weightsReused"] = details is not None
        status["weightFightsReplayed"] = 0
        bases = {}
        if details is None:
            measured = probe_engine(scorer,weight_cache,digest,fields,bases=bases)
            if native:
                weights,details,errors = (slopes(measured,player.request,weight_progress,fields,with_errors=True)
                                         if fields else ({},[],{}))
            else:
                weights,details = slopes(measured,player.request,weight_progress,fields) if fields else ({},[])
            status.update(weightFights=measured.executed,weightFightsReplayed=measured.reused)
            if weight_cache:
                weight_cache.put_weights(digest,details)
        elif native:
            weights,errors = gear_core.read_weights(details,fields,WEIGHT_STEPS)
        else:
            indices = dict(FIELDS)
            weights = {}
            for row in details:
                index = indices[row["stat"]]
                weights[index] = weights.get(index,0)+row["dpsPerUnit"]/len(WEIGHT_STEPS)
        status["weights"] = details
        weapon_weights = {}
        if any(slot in options for slot in (14,15,16)):
            key = digest+":weapon-dps-v1"
            hand_rows = weight_cache.get_weights(key) if weight_cache else None
            status["weaponWeightsReused"] = hand_rows is not None
            if hand_rows is None:
                event("weaponWeights")
                hands = probe_engine(scorer,weight_cache,key,WEAPON_FIELDS,bases=bases)
                hand_weights,hand_rows = slopes(hands,player.request,fields=WEAPON_FIELDS,add=weapon_perturb)
                status["weightFightsReplayed"] += hands.reused
                if weight_cache:
                    weight_cache.put_weights(key,hand_rows)
            elif native:
                hand_weights,_ = gear_core.read_weights(hand_rows,WEAPON_FIELDS,WEIGHT_STEPS,True)
            if native:
                weapon_weights = {14+i:v for i,v in hand_weights.items()}
            else:
                for hand,slot in zip(SLOTS[14:17],(14,15,16),strict=True):
                    weapon_weights[slot] = statistics.mean(row["dpsPerUnit"] for row in hand_rows if row["stat"]==hand)
            status["weaponWeights"] = hand_rows
            status["weaponWeightFights"] = 0 if status["weaponWeightsReused"] else hands.executed
        spans = native.ranges(weights) if native else stat_corners.all_ranges(player,options,weights)
        axes,curve_axes = (gear_core.designs(spans,weights,stat_curves.RATINGS,stat_curves.MAX_AXES)
                           if native else stat_corners.designs(spans,weights))
        if axes:
            def corner_progress(done,total):
                completed = 0 if status["weightsReused"] else len(fields)*len(WEIGHT_STEPS)*len(WEIGHT_SEEDS)
                status.update(weightsDone=completed+done,weightsTotal=completed+total)
                event("weights")
            model,key,reused,corner_cost = stat_corners.calibrate(
                scorer,player.request,axes,digest,weight_cache,corner_progress,with_cost=True)
            def curve_progress(done,total):
                corner_progress(len(model.means)+done,len(model.means)+total)
            curves,curve_key,curve_reused,cost = stat_curves.calibrate(
                scorer,player.request,curve_axes,digest,weight_cache,curve_progress)
            if native:
                fitted,labels = native.fit(model,curves,weights,errors,weapon_weights,limit,stat_curves.RATINGS)
                model = stat_corners.Corners(axes,model.means,tuple(c for c,(active,_) in zip(curves,labels,strict=True) if active))
            else:
                model = model.with_curves(curves)
                fitted = model.adjusted(weights)
                labels = [(c.material(),c.boundaries()) for c in curves]
            status.update(curveProfile=curve_key,curvesReused=curve_reused,curveFights=cost,
                          statCurves=[dict(c.record(),stat=stat_corners.NAMES[c.stat],applied=active,
                                           observedBreakpoints=knots) for c,(active,knots) in zip(curves,labels,strict=True)])
            status.update(cornerProfile=key,cornersReused=reused,
                          cornerFights=corner_cost,
                          cornerWeights=[dict(stat=stat_corners.NAMES[i],low=lo,high=hi,dpsPerUnit=fitted[i])
                                         for i,lo,hi in axes])

        if not native:
            errors = stat_corners.weight_errors(details)

    def preview(domain, replay_quick=False):
        def propose(coefficients, calibration=None):
            if native:
                return native.quick(domain, coefficients, weapon_weights, limit, calibration)
            return quick_baskets(player,book,domain,coefficients,budget,limit,weapon_weights,calibration)
        if not direct and model is None:
            return propose(weights)
        reserved = ()
        size = (native.size if domain is options else native.own_size) if native else math.prod(map(len,domain.values()))
        small = size<=limit
        if small:
            # On small searches, score every legal combination before any slot shortlist.
            if native:
                pool = native.small(domain)
            else:
                pool = []
                for items in product(*domain.values()):
                    gear = list(player.original)
                    for slot,item in zip(domain,items,strict=True):
                        gear[slot] = item
                    gear = tuple(gear)
                    if not in_scope(gear):
                        continue
                    if player.valid(gear) and player.receipt(gear,book,budget) is not None:
                        pool.append(gear)
        elif native:
            pool,probes = native.preview(domain,(mode=="quick" or replay_quick) and iterations>100)
            if probes:
                scores = []
                for start in range(0,len(probes),WINDOW):
                    event("simulate" if replay_quick else "weights")
                    measured = battles.measure(probes[start:start+WINDOW],iterations if replay_quick else 32)
                    scores.extend(row[:32] for row in measured)
                pool = native.refine(pool,probes,baseline,scores)
        else:
            reserved = stat_corners.boundary_swaps(player,book,budget,domain,model,limit)
            # Keep both beams. A local slope can miss a strong purchase after other swaps.
            pool = list(dict.fromkeys(g for pair in zip_longest(propose(fitted,model),propose(weights))
                                      for g in pair if g is not None))
            if (mode=="quick" or replay_quick) and iterations>100 and len(pool)>limit:
                score = item_score(player,fitted,weapon_weights)
                estimate = basket_estimator(player,score,stat_corners.interactions(player,model,fitted))
                pool = swap_calibration.refine(player,book,budget,pool,estimate,battles,baseline,
                                               limit,lambda: event("simulate" if replay_quick else "weights"),
                                               full_iterations=iterations if replay_quick else None)
        if direct:
            return pool
        if native:
            selected,screened = native.screen(domain,pool,base_dps,reserve=not small)
        else:
            selected,screened = stat_corners.screen(player,book,budget,pool,weights,model,base_dps,limit,reserved,errors=errors)
        if not replay_quick:
            status["previewScreened"] += screened
        return selected

    early = preview(options)
    if hasattr(book,"improvements"):
        if native:
            early = native.merge(early,preview(native.own))
        else:
            own = {s:[w for w in items if w.base==player.original[s].base and w.suffix==player.original[s].suffix]
                   for s,items in options.items()}
            upgrades = preview(own)
            early = list(dict.fromkeys(g for pair in zip_longest(early,upgrades) for g in pair if g is not None))
    if not all(map(in_scope, early)):
        raise ValueError("Preview changed a locked slot")
    status["previewCount"] = len(early)
    def restore(row):
        items = list(player.original)
        for change in row["changes"]:
            items[SLOTS.index(change["slot"])] = Worn.from_item(change["item"])
        return tuple(items)

    initial = status["bestDps"]
    def consider(g,receipt,samples,leaders):
        cost,ids = receipt
        if native:
            def encoded(items):
                return [native.ids[w] for w in items]
            def score(info):
                return info["dps"],info["copper"],encoded(restore(info))
            efficient = leaders["bestValue"]
            answer = gear_core.decide(baseline,samples,base_dps,cost,encoded(g),score(leaders["bestDps"]),
                                      (efficient["gainPerGold"],*score(efficient)) if efficient else None)
            if answer is None:
                return
            wins,saves,dps,gain,value,error = answer
        else:
            dps = statistics.mean(samples)
            gain = dps-base_dps
            value = gain*COPPER_PER_GOLD/cost if cost>0 and gain>0 else None
            current = leaders["bestDps"]
            efficient = leaders["bestValue"]
            wins = (-dps,cost,g)<(-current["dps"],current["copper"],restore(current))
            saves = value is not None and (not efficient or
                (-value,-dps,cost,g)<(-efficient["gainPerGold"],-efficient["dps"],efficient["copper"],restore(efficient)))
            if not wins and not saves:
                return
            paired = [b-a for a,b in zip(baseline,samples,strict=True)]
            error = statistics.stdev(paired)/math.sqrt(iterations)
            # Match the web acceptance criterion before replacing either leader.
            # Otherwise a noisy outlier can hide an already confirmed improvement.
            if not math.isfinite(gain) or not math.isfinite(error) or gain <= 1.96*error:
                return
        changes = receipt.changes(player,g,book) if native else changes_for(player,g,book)
        # Consumable and equipment listing IDs can collide across auction namespaces.
        lines = []
        if hasattr(book,"improvements"):
            lines = receipt.enhancements() if native else book.improvements.payment(player,g,book,budget,details=True)
        wanted = set(receipt.equipment_ids) if native else set(Counter(ids)-Counter(x["id"] for x in lines))
        purchased = [dict(id=lot.id,name=catalog.name(v),copper=lot.copper,quantity=lot.quantity)
                     for v in sorted({x.variant for x in g if x.base})
                     for lot in book.by_item.get(v,()) if lot.id in wanted]
        if hasattr(book,"improvements"):
            purchased.extend(lines)
            for change in changes:
                w = Worn.from_item(change["item"])
                if w.enchant:
                    change["enchantName"] = player.enchant_effect(w)["name"]
        row = dict(changes=changes,lots=ids,purchases=purchased,copper=cost,dps=dps,gain=gain,gainPerGold=value,
                   gainStandardError=error)
        if status["engineRevision"] == raid_engine.REVISION:
            missing = raid_engine.missing_summons(player.original, g)
            if missing:
                row["missingSummons"] = missing
        if wins:
            leaders["bestDps"] = row
        if saves:
            leaders["bestValue"] = row

    def measure(rows,n):
        out = []
        status.update(roundIterations=n,roundTotal=len(rows),roundDone=0)
        for offset in range(0,len(rows),WINDOW):
            if mode=="quick":
                event("simulate")
            out.extend(battles.measure([g for g,_ in rows[offset:offset+WINDOW]],n))
            status["roundDone"] = len(out)
        return out

    def eligible(gears, totals):
        candidates = []
        if native:
            for g,invoice in zip(gears,native.receipts(gears),strict=True):
                if not invoice.valid:
                    totals["incompatible"] += 1
                elif invoice.price is None:
                    totals["unaffordable"] += 1
                elif g!=player.original:
                    candidates.append((g,invoice))
            return candidates
        for g in gears:
            if not in_scope(g) or not player.valid(g):
                totals["incompatible"] += 1
                continue
            receipt = player.receipt(g,book,budget)
            if receipt is None:
                totals["unaffordable"] += 1
            elif g!=player.original:
                candidates.append((g,receipt))
        return candidates

    # For bounded domains a noisy early fight must never eliminate a pair.
    screen_rounds = iterations>100 and domain_size>24
    def evaluate(gears):
        candidates = eligible(gears, counts)
        if mode=="quick" and screen_rounds:
            for n in (32,100):
                if len(candidates)<2:
                    break
                screened=candidates
                samples = measure(candidates,n)
                kept = (gear_core.screen(candidates,samples,baseline,budget,domain_size) if native
                        else survivors(candidates,samples,baseline))
                if not native and n == 32:
                    short = dict(zip((g for g,_ in screened), samples, strict=True))
                    kept = free_finalists(kept, short, budget, domain_size, n)
                status["pendingCut"+str(n)] = len(candidates)-len(kept)
                candidates = kept
        status["roundIterations"] = iterations
        if candidates:
            if mode=="quick" and len(candidates)>2:
                # The screening round only orders work. Publish complete, paired
                # fights for the front-runners while the rest are still running.
                if screen_rounds:
                    scores=dict(zip((g for g,_ in screened),samples,strict=True))
                    if native:
                        finalists=gear_core.finalists(candidates,scores,budget,domain_size,True)
                    else:
                        candidates.sort(key=lambda pair:-statistics.mean(scores[pair[0]]))
                        finalists=free_finalists(candidates,scores,budget,domain_size)
                    status["shortlistSkipped"]=len(candidates)-len(finalists)
                    candidates=finalists
                leaders={k:status[k] for k in ("bestDps","bestValue")}
                status.update(roundTotal=len(candidates),roundDone=0)
                offset=0
                while offset<len(candidates):
                    size=2 if offset==0 else WINDOW
                    rows=candidates[offset:offset+size]
                    measured=battles.measure([g for g,_ in rows],iterations)
                    for (g,receipt),values in zip(rows,measured,strict=True):
                        consider(g,receipt,values,leaders)
                    offset+=len(rows)
                    status.update(roundDone=offset,provisional=dict(leaders))
                    event("simulate",True)
                status.pop("provisional")
                status.update(leaders)
            else:
                scores = measure(candidates,iterations)
                for (g,receipt),samples in zip(candidates,scores,strict=True):
                    consider(g,receipt,samples,status)
            counts["scored"] += len(candidates)
        if player.original in gears:
            counts["scored"] += 1
        for n in ("32","100"):
            counts["cut"+n] += status.pop("pendingCut"+n,0)
        status["visited"] += len(gears)

    # Only complete windows advance the durable cursor. If killed mid-batch,
    # restart that window using the saved samples, never provisional leaders.
    if resume:
        if (resume["domainSize"]!=status["domainSize"] or resume["weightProfile"]!=digest
                or resume.get("cornerProfile")!=status["cornerProfile"]
                or resume.get("curveProfile")!=status["curveProfile"]):
            raise ValueError("Search inputs changed since pause")
        for label in ("bestDps", "bestValue"):
            if resume.get(label) and not in_scope(restore(resume[label])):
                raise ValueError("Saved plan changed a locked slot")
        for k in ("visited","bestDps","bestValue","earlyCursor","cursor","weightFights","weaponWeightFights","cornerFights","curveFights"):
            if k in resume:
                status[k] = resume[k]
        for k in counts:
            counts[k] += resume.get(k,0)
    status.setdefault("cursor","0")
    status.setdefault("earlyCursor",0)
    event("simulate",True)
    while status["earlyCursor"]<len(early):
        start_at = status["earlyCursor"]
        size = len(early) if mode=="quick" else (3 if start_at==0 else WINDOW)
        window = early[start_at:start_at+size]
        evaluate(window)
        status["earlyCursor"] += len(window)
        event("simulate",True)
    if mode=="full":
        if not hasattr(book,"improvements"):
            # Preview and exhaustive search share the same gear, combat seeds,
            # and auction snapshot. Reuse the complete fights already measured.
            comparison = (resume or {}).get("quickComparison")
            if comparison is None:
                # Preserve the original full-search cursor, including paused jobs.
                # The quick beam additionally calibrates repeated slot swaps.
                quick_gears = preview(options, replay_quick=True) if model and iterations>100 and domain_size>limit else early
                rows = eligible(quick_gears,dict(incompatible=0,unaffordable=0))
                scores = {}
                for offset in range(0,len(rows),WINDOW):
                    gears = [g for g,_ in rows[offset:offset+WINDOW]]
                    scores.update(zip(gears,battles.measure(gears,iterations),strict=True))
                if screen_rounds:
                    for n in (32,100):
                        if len(rows)<2:
                            break
                        samples = [scores[g][:n] for g,_ in rows]
                        if native:
                            rows = gear_core.screen(rows,samples,baseline,budget,domain_size)
                        else:
                            rows = survivors(rows,samples,baseline)
                            if n == 32:
                                rows = free_finalists(rows, scores, budget, domain_size, n)
                    rows = (gear_core.finalists(rows,scores,budget,domain_size,False) if native
                            else free_finalists(rows,scores,budget,domain_size))
                comparison = dict(bestDps=initial,bestValue=None,scored=len(rows)+int(player.original in quick_gears))
                for gear,receipt in rows:
                    consider(gear,receipt,scores[gear],comparison)
            status["quickComparison"] = comparison
        seen = set(early)
        # A prefix can only need more physical copies as slots are filled.
        # Leave every unassigned slot empty and credit the entire owned stock.
        if not native:
            spans = []
            span = domain_size
            fixed = list(player.original)
            for slot,items in options.items():
                fixed[slot] = EMPTY
                span //= len(items)
                spans.append((slot,items,span))
        cursor = int(status["cursor"])
        while cursor<domain_size:
            window = []
            stop = min(cursor+256,domain_size)
            if native:
                cursor, window, invalid, expensive = native.resume(cursor, seen, WINDOW)
                counts["incompatible"] += invalid
                counts["unaffordable"] += expensive
                status["visited"] += invalid + expensive
            while not native and cursor<stop and len(window)<WINDOW:
                gear = fixed.copy()
                for slot,items,span in spans:
                    gear[slot] = items[(cursor//span)%len(items)]
                    if span>1 and cursor%span==0:
                        if not player.valid(gear):
                            reason = "incompatible"
                        elif player.receipt(gear,book,budget) is None:
                            reason = "unaffordable"
                        else:
                            continue
                        # All preview rows have a valid, affordable receipt, so
                        # none can be inside a rejected block.
                        cursor += span
                        counts[reason] += span
                        status["visited"] += span
                        break
                else:
                    cursor += 1
                    g = tuple(gear)
                    if g not in seen:
                        window.append(g)
            evaluate(window)
            status["cursor"] = str(cursor)
            event("simulate")
    status["domainExhausted"] = status["visited"]==domain_size and not (counts["cut32"] or counts["cut100"])
    status["comparisons"] = []
    for preset in comparisons:
        event("compare",True)
        encounter = apply(document["encounter"],preset)
        labels = [k for k in ("bestDps","bestValue") if status[k]]
        gears = [player.original]+[restore(status[k]) for k in labels]
        scores = battles.measure(gears,iterations,encounter)
        base = mean(scores[0])
        row = dict(**preset,baselineDps=base)
        for label,values in zip(labels,scores[1:],strict=True):
            if native:
                damage,gain = gear_core.scenario(values,base)
            else:
                damage = mean(values)
                gain = damage-base
            row[label] = dict(dps=damage,gain=gain)
        status["comparisons"].append(row)
    if set_bundle is not None:
        from set_effects import compare_winners
        effects = compare_winners(set_bundle,player,status,baseline,restore,battles,lambda:event("sets",True))
        if effects:
            status["setEffects"] = effects
    event("done",True)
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
    with CombatPool(args.bundle/"score") as engine:
        result=run(engine,json.loads(args.profile.read_bytes()),catalog,book,args.house_faction,
                   args.budget_gold*COPPER_PER_GOLD,[SLOTS.index(s) for s in args.slots] if args.slots else None,args.mode)
    print(json.dumps(dict(result,marketUpdated=snapshot["updated"]),allow_nan=False))


if __name__ == "__main__":
    main()
