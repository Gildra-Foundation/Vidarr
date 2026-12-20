"""Paired, bounded one-stat response curves. A measured plateau is not a hard game cap."""
from dataclasses import dataclass
import hashlib
import json
import math
import statistics
import gear_core

from combat_batches import batch
from reference_calibrate import FIELDS, perturb


SEEDS = (1830203, 5638049)
ITERATIONS = 32
MAX_POINTS = 32  # Includes one shared zero per seed.
CONFIRM_ITERATIONS = 160
CONFIRM_POINTS = 8
MAX_FIGHTS = (MAX_POINTS*ITERATIONS+CONFIRM_POINTS*CONFIRM_ITERATIONS)*len(SEEDS)
MAX_AXES = 6
RATINGS = tuple(dict(FIELDS)[name] for name in (
    "StatHitRating","StatExpertiseRating","StatCritRating","StatHasteRating","StatArmorPenetration"))


@dataclass(frozen=True)
class Curve:
    stat: int
    knots: tuple
    segments: tuple
    errors: tuple = ()

    def material(self):
        """Use rating evidence even at zero slope. Reject unsupported curvature elsewhere."""
        if self.stat in RATINGS:
            return True
        if "plateau" in self.segments:
            return any(kind!="plateau" for kind in self.segments)
        (lo,a),(hi,b) = self.knots[0],self.knots[-1]
        for j,(x,y) in enumerate(self.knots[1:-1],1):
            t = (x-lo)/(hi-lo)
            residual = abs(y-(a+(b-a)*t))
            # These errors share a baseline. Sum standard errors instead of
            # treating correlated measurements as independent.
            uncertainty = self.errors[j]+(1-t)*self.errors[0]+t*self.errors[-1]
            if residual>max(1e-8,2*uncertainty):
                return True
        return False

    def radius(self,x):
        if not x or not self.errors:
            return 0
        for j,((a,_),(b,_)) in enumerate(zip(self.knots,self.knots[1:])):
            if a<=x<=b:
                t = (x-a)/(b-a)
                return 3*((1-t)*self.errors[j]+t*self.errors[j+1])
        return math.inf

    def at(self,x):
        if x < self.knots[0][0] or x > self.knots[-1][0]:
            return None
        for (lo,a),(hi,b) in zip(self.knots,self.knots[1:]):
            if x==lo:
                return a
            if x<=hi:
                return a+(b-a)*((x-lo)/(hi-lo))
        raise ValueError("Incomplete stat curve")

    def risky(self,x):
        if not x:
            return False
        if self.at(x) is None:
            return True
        # Guard both directions, including a loss of hit when the local slope is zero.
        # A stat with no measured influence anywhere is not evidence for a breakpoint.
        if all(k=="plateau" for k in self.segments):
            return self.stat in RATINGS
        for j,kind in enumerate(self.segments):
            left,right = self.knots[j][0],self.knots[j+1][0]
            if right < min(0,x) or left > max(0,x):
                continue
            if kind in ("noise","falling","plateau","diminishing"):
                return True
        return False

    def boundaries(self):
        # These are sampled breakpoints, not engine-provided hard caps.
        return tuple(self.knots[j][0] for j in range(1,len(self.segments))
                     if (self.segments[j-1]=="plateau")!=(self.segments[j]=="plateau")
                     or self.segments[j]=="diminishing")

    def record(self):
        return dict(stat=self.stat,knots=self.knots,segments=self.segments,errors=self.errors)


def _measure(stat,points,baseline):
    """Compare matched fights. An unchanged mean alone cannot establish a plateau."""
    knots,segments,errors = [],[],[]
    previous = None
    slope = None
    for x,values in sorted(points.items()):
        paired = [v-b for v,b in zip(values,baseline,strict=True)]
        gain = statistics.mean(paired)
        errors.append(statistics.stdev(paired)/math.sqrt(len(paired)))
        if previous is not None:
            width = x-knots[-1][0]
            diffs = [(b-a)/width for a,b in zip(previous,values,strict=True)]
            current = statistics.mean(diffs)
            se = statistics.stdev(diffs)/math.sqrt(len(diffs))
            if not any(diffs):
                kind = "plateau"
            elif abs(current)<=2*se:
                kind = "noise"
            elif current<0:
                kind = "falling"
            elif slope is not None and current < .75*slope:
                kind = "diminishing"
            else:
                kind = "rising"
            segments.append(kind)
            slope = current
        knots.append((x,gain))
        previous = values
    return Curve(stat,tuple(knots),tuple(segments),tuple(errors))


def _refine(curve):
    """Spend remaining probes on the non-flat side of a knee, then curved intervals."""
    candidates = []
    if not curve.material():
        return candidates
    for j,(x,y) in enumerate(curve.knots[1:-1],1):
        a,b = curve.knots[j-1]
        c,d = curve.knots[j+1]
        error = abs(y-(b+(d-b)*(x-a)/(c-a)))
        kinds = curve.segments[j-1:j+1]
        edge = "plateau" in kinds and kinds[0]!=kinds[1]
        if not edge and curve.stat not in RATINGS and "noise" in kinds:
            continue
        # A cap near the high end can be hidden by a nearly linear midpoint.
        # Check wide rating intervals once before relying on the residual.
        wide = curve.stat in RATINGS and len(curve.knots)<=5 and max(x-a,c-x)>=16
        if not (wide or edge) and error<=max(1e-8,.04*abs(d-b)):
            continue
        for left,right,kind in ((a,x,kinds[0]),(x,c,kinds[1])):
            if kind!="plateau" and right-left>1:
                candidates.append((edge, right-left if wide else 0, error, curve.stat,(left+right)//2))
    return candidates


def _sample_window(scorer, trials, cache, profile, n):
    """Reuse exact paired measurements across designs, never fitted segments."""
    store = cache if hasattr(cache,"get_fights") and hasattr(cache,"put_fights") else None
    if store is None:
        keys = list(range(len(trials)))
        saved = {}
    else:
        # Owner, database and scorer revision are scoped by WeightCache.
        # Hash the actual request including perturbation, seed and precision.
        keys = ["curve-sample-v1:"+hashlib.sha256(json.dumps(
            [profile,trial],sort_keys=True,separators=(",",":"),allow_nan=False
        ).encode()).hexdigest() for trial in trials]
        saved = store.get_fights(keys)
    def valid(row):
        return len(row)==n and all(map(math.isfinite,row))
    missing = {key:trial for key,trial in zip(keys,trials,strict=True)
               if key not in saved or not valid(saved[key])}
    if missing:
        rows = batch(scorer,list(missing.values()))
        if len(rows)!=len(missing) or not all(map(valid,rows)):
            raise ValueError("Incomplete paired curve samples")
        measured = dict(zip(missing,rows,strict=True))
        if store is not None:
            store.put_fights(measured)
        saved.update(measured)
    return [saved[key] for key in keys], n*len(missing)


def calibrate(scorer,request,axes,profile,cache,progress):
    """Fit around the actual equipment. Cache only a complete, deterministic design."""
    contract = [profile,axes,SEEDS,ITERATIONS,MAX_POINTS,CONFIRM_ITERATIONS,CONFIRM_POINTS]
    key = "curves-v1:"+hashlib.sha256(json.dumps(contract,separators=(",",":")).encode()).hexdigest()
    saved = cache.get_weights(key) if cache else None
    if saved is not None:
        curves = tuple(Curve(r["stat"],tuple(map(tuple,r["knots"])),tuple(r["segments"]),tuple(r["errors"])) for r in saved)
        return curves,key,True,0

    points = {i:{} for i,_,_ in axes}
    used = cost = 0
    def sample(group,n=ITERATIONS,only=None):
        nonlocal used,cost
        for start in range(0,len(group),4):
            progress(used,MAX_POINTS+CONFIRM_POINTS)
            trials = []
            part = group[start:start+4]
            for i,x in part:
                for seed in SEEDS:
                    probe = dict(request,simOptions=dict(request["simOptions"],iterations=n,
                                                       randomSeed=str(seed)))
                    trials.append(perturb(probe,i,x) if x else probe)
            samples, charged = _sample_window(scorer,trials,cache,profile,n)
            for j,(i,x) in enumerate(part):
                values = tuple(v for row in samples[j*len(SEEDS):(j+1)*len(SEEDS)] for v in row)
                if i is None:
                    for stat,axis in points.items():
                        if only is None or only==stat:
                            axis[0] = values
                else:
                    points[i][x] = values
            used += len(part)
            cost += charged

    if gear_core.library():
        turn = -1
        while True:
            config = dict(axes=axes, ratings=RATINGS, max_points=MAX_POINTS, confirm_points=CONFIRM_POINTS,
                          round=turn, used=used)
            tasks,confirm,results = gear_core.exchange(10,config,[(i,list(rows.items())) for i,rows in points.items()])
            if not tasks:
                curves = tuple(Curve(r["stat"],tuple(map(tuple,r["knots"])),tuple(r["segments"]),tuple(r["errors"])) for r in results)
                break
            probes = [(i,int(x) if x.is_integer() else x) for i,x in tasks]
            sample(probes, CONFIRM_ITERATIONS if confirm is not None else ITERATIONS, confirm)
            turn = 3 if confirm is not None else turn+1
    else:
        initial = [(None,0)]
        for i,lo,hi in axes:
            offsets = {lo,hi,lo//2,hi//2}
            initial.extend((i,x) for x in sorted(offsets) if x)
        if len(initial)>MAX_POINTS:
            raise ValueError("Too many curve probes")
        sample(initial)
        def fitted():
            return tuple(_measure(i,data,data[0]) for i,data in points.items())
        curves = fitted()
        for _ in range(2):
            choices = sorted((u for curve in curves for u in _refine(curve)),reverse=True)
            # Reserve a second pass and keep every axis affordable to confirm.
            extra = []
            for _,_,_,i,x in choices:
                if len(extra)>=min(6,MAX_POINTS-used):
                    break
                selected = sum(axis==i for axis,_ in extra)
                if selected<min(2,CONFIRM_POINTS-len(points[i])) and (i,x) not in extra:
                    extra.append((i,x))
            if not extra:
                break
            sample(extra)
            curves = fitted()
        # If a high-variance rating hits a plateau, confirm the entire response on
        # longer paired streams. Replace the pilot instead of counting its prefix twice.
        uncertain = [c for c in curves if c.stat in RATINGS and len(c.knots)<=CONFIRM_POINTS
                     and "plateau" in c.segments and max(c.errors)>0
                     and max(c.errors)*16 > max(abs(y) for _,y in c.knots)]
        if uncertain:
            c = max(uncertain,key=lambda t:max(t.errors))
            sample([(None,0)]+[(c.stat,x) for x,_ in c.knots if x],CONFIRM_ITERATIONS,c.stat)
            curves = fitted()
    progress(used,used)
    if cache:
        cache.put_weights(key,[c.record() for c in curves])
    return curves,key,False,cost
