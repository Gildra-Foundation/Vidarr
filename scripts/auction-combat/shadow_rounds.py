"""Offline-only decisions. No estimated upper endpoint is a proof of elimination."""
import math
from statistics import mean, stdev, pstdev


def verify(early, full, n):
    if len(early) != n or early != full[:n]:
        raise ValueError("Changed sample order, length or RNG stream")


def bill(rounds, continuation):
    total = prev = 0
    for end, size in rounds:
        total += (end - prev) * size
        if continuation:
            prev = end
    return total


def leaders(base, rows, prices, paired):
    eligible = []
    for i, (row, cost) in enumerate(zip(rows, prices, strict=True)):
        gain = mean(row) - mean(base)
        error = (stdev([x-y for x, y in zip(row, base, strict=True)]) / math.sqrt(len(row))
                 if paired else math.hypot(pstdev(row)/math.sqrt(len(row)), pstdev(base)/math.sqrt(len(base))))
        if gain > 1.96 * error:
            eligible.append((gain, -cost, -i))
    if not eligible:
        return None, None
    return -max(eligible)[2], -max(eligible, key=lambda x: (-x[0]/x[1], *x))[2]


def screen(base, rows, prices, n, paired, wide=False):
    """Paid window with no prior incumbent. Retail rows start after warmup."""
    def radius(values, dps, count):
        se = (stdev(values) if paired else pstdev(values)) / math.sqrt(len(values))
        return 3 * max(se, .1*dps/math.sqrt(count))

    baseline_width = 0 if paired else radius(base, mean(base), len(base)+1)
    bounds = []
    for row, cost in zip(rows, prices, strict=True):
        values = row[:n if paired else n-1]
        dps = mean(values)
        if paired:
            deltas = [x-y for x, y in zip(values, base[:n], strict=True)]
            gain = mean(deltas)
            width = radius(deltas, dps, n)
        else:
            gain = dps - mean(base)
            width = radius(values, dps, n)
        if wide:
            # Independent block disagreement. Never tighten the existing envelope.
            mid = len(values)//2
            width += abs(mean(values[:mid])-mean(values[mid:]))
        bounds.append((gain-width, gain+width, cost))
    peak = max([-baseline_width] + [low for low, _, _ in bounds])
    value = max([0.] + [(low-baseline_width)/c for low, _, c in bounds])
    return [i for i, (_, high, cost) in enumerate(bounds) if high >= peak or (high + baseline_width)/cost >= value]
