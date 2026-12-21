"""Offline-only residual probes. Intervals guide diagnostics, never authorize pruning."""
import math
import random

RETAIL = [(-75,75),(-150,240),(-320,320),(-250,250),(-100,150)]


def training(bounds):
    rng = random.Random(6332801)
    columns = []
    for lo,hi in bounds:
        col = [round(lo+(hi-lo)*(j+.5)/48) for j in range(48)]
        rng.shuffle(col)
        columns.append(col)
    return list(zip(*columns,strict=True))


def threshold(counts):
    """Grid midpoints where a recurring ability crosses an integer mean cast count."""
    out = []
    for (lo,left),(hi,right) in zip(counts,counts[1:]):
        if any(min(left[k],right[k])>=5 and math.floor(left[k])!=math.floor(right[k])
               for k in left.keys() & right.keys()):
            out.append((lo+hi)/2)
    return out


def calibrate(errors):
    """Finite sample 90% split conformal radius under exchangeability."""
    if not errors or not all(math.isfinite(x) and x>=0 for x in errors):
        raise ValueError("Invalid error")
    rank = math.ceil(.9*(len(errors)+1))
    return sorted(errors)[rank-1] if rank<=len(errors) else math.inf


def decide(gains, prices, radius):
    """Diagnostic overlap count only. Always simulate in the application."""
    if not math.isfinite(radius):
        return list(range(len(gains)))
    rows = list(zip(gains,prices,strict=True))
    peak = max([0.]+[g-radius for g,_ in rows])
    value = max([0.]+[(g-radius)/p for g,p in rows])
    return [i for i,(g,p) in enumerate(rows) if g+radius>=peak or (g+radius)/p>=value]


def fit(rows, gains, knots, haste, method):
    """Learn a correction to the existing game-specific prediction, anchored at zero."""
    from itertools import combinations
    samples = list(zip(rows,gains,strict=True))
    if method=="local":
        def local(row):
            if not any(row):
                return 0.
            def distance(sample):
                other = sample[0]
                crossing = sum((row[haste]>k)!=(other[haste]>k) for k in knots)
                return .1+sum((x-y)**2 for x,y in zip(row,other,strict=True))+.25*crossing
            near = sorted(samples,key=distance)[:7]
            return sum(s[1]/distance(s) for s in near)/sum(1/distance(s) for s in near)
        return local
    if method!="triple":
        raise ValueError(method)

    def features(row):
        return ([x*y*z for x,y,z in combinations(row,3)] +
                [max(0.,row[haste]-k)-max(0.,-k) for k in knots])

    x = list(map(features,rows))
    n = len(x[0])
    # Small ridge-regularized normal equations with partial pivoting.
    a = [[sum(r[i]*r[j] for r in x)+(.15 if i==j else 0.) for j in range(n)]
         +[sum(r[i]*v for r,v in zip(x,gains,strict=True))] for i in range(n)]
    for i in range(n):
        best = max(range(i,n),key=lambda j:abs(a[j][i]))
        a[i],a[best] = a[best],a[i]
        a[i] = [v/a[i][i] for v in a[i]]
        for j in range(n):
            if j!=i:
                a[j] = [v-a[j][i]*b for v,b in zip(a[j],a[i],strict=True)]
    return lambda row: sum(r[-1]*v for r,v in zip(a,features(row),strict=True))


def replay_losses(gains, prices, ids):
    """Compare exact objective values. Any tied true maximum is acceptable."""
    lost = []
    for key,denom in (("dps",[1]*len(gains)),("value",prices)):
        ratios = [x/y for x,y in zip(gains,denom,strict=True)]
        if max([0.]+[ratios[i] for i in ids]) < max([0.]+ratios):
            lost.append(key)
    return lost
