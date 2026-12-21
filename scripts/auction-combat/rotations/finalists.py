"""Offline-only checks. Never use a partial score as a reported result."""
import math
import statistics


def group(states):
    """Callers supply complete immutable combat inputs, including seed and release."""
    unique, slots, seen = [], [], {}
    for key in states:
        if not isinstance(key,bytes) or not key:
            raise ValueError("Incomplete combat state")
        if key not in seen:
            seen[key]=len(unique)
            unique.append(key)
        slots.append(seen[key])
    return unique,slots


def paired_loss(baseline, prefix, *, display=False):
    """Necessary condition for a significant gain on a fixed paired 750-fight run.

    Given prefix mean delta p, final mean delta d, prefix length k and
    m missing samples, the final sample standard error is at least
    abs(d-p) * sqrt(k/(m*749)). Within the last three fights the factor
    after multiplying by 1.96 exceeds 1.12. Leave ample room for rounding.
    Only applicable to valid finite, nonnegative paired combat streams.
    """
    if display or len(baseline)!=750 or not 747<=len(prefix)<750:
        return False
    if not all(math.isfinite(x) and 0<=x<=1e100 for x in (*baseline,*prefix)):
        return False
    base=statistics.mean(baseline)
    delta=statistics.mean(x-y for x,y in zip(prefix,baseline))
    return delta < -1e-8*(1+base)


def must_measure(engine,baseline,prefix,display):
    # Retail needs unpaired precision, peak, single cards and uncertainty.
    return engine!="forever" or not paired_loss(baseline,prefix,display=display)


def below_both(baseline,prefix,cost,peak,value,*,display=False):
    """Conservative cap on an *accepted* gain, including a positive prefix.

    All comparisons are strict. Keep every potential tie and every row
    with required standalone output. Prices are already settled in copper.
    """
    if display or len(baseline)!=750 or not 747<=len(prefix)<750:
        return False
    if type(cost) is not int or not 0<=cost<=2**53-1:
        return False
    if cost and (value is None or not math.isfinite(value) or value<=0):
        return False
    if not all(math.isfinite(x) and 0<=x<=1e100 for x in (*baseline,*prefix,peak)):
        return False
    base=statistics.mean(baseline)
    delta=statistics.mean(x-y for x,y in zip(prefix,baseline))
    factor={747:9,748:4,749:2.1}[len(prefix)]
    cap=factor*(max(0.,delta)+1e-8*(1+base))
    return base+cap<peak and (not cost or cap*10000/cost<value)
