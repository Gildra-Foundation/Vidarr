"""Measure only the set thresholds crossed by a confirmed search result."""
from collections import Counter
from copy import deepcopy
import json
import math
import statistics
import gear_core
import subprocess

from inventory import WOWSIMS
from raid_engine import REVISION as RAID_REVISION
from native_sets import RULES


def membership(catalog, gear):
    if gear_core.library():
        items = [catalog.items[w.base] for w in gear if w.base]
        return Counter(dict(gear_core.exchange(21,None,items)))
    counts = Counter()
    for worn in gear:
        if worn.base:
            item = catalog.items[worn.base]
            key = item.get("setId") or item.get("setName")
            if key:
                counts[key] += 1
    return counts


def simulate(bundle, request, before, after):
    if (bundle/"WOWSIMS-REVISION").read_text().strip() not in (WOWSIMS, RAID_REVISION):
        raise ValueError("Unexpected set comparator version")
    def equip(gear):
        document = deepcopy(request)
        document["raid"]["parties"][0]["players"][0]["equipment"]["items"] = [w.proto() for w in gear]
        return document
    data = dict(before=equip(before),after=equip(after))
    result = subprocess.run([bundle/"set-delta"],input=json.dumps(data,allow_nan=False).encode(),
                            stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,check=True,timeout=90)
    return json.loads(result.stdout)


def summarize(control, baseline, winner, counts_before, counts_after):
    """Difference of paired deltas. Interacting bonuses are disabled together."""
    n = len(baseline)
    if n<2 or len(winner)!=n:
        raise ValueError("Incomplete set comparison")
    seen = set()
    def side(key, actual, counts, opposite):
        row = control[key]
        bonuses = row["bonuses"]
        if not isinstance(bonuses,list):
            raise ValueError("Missing set thresholds")
        if not bonuses:
            if "scores" in row:
                raise ValueError("Scores for unchanged set")
            return actual
        for bonus in bonuses:
            ident,count = bonus["id"],bonus["count"]
            if (set(bonus)!={"id","count","name"} or type(ident) is not int or ident<=0
                    or type(count) is not int or not isinstance(bonus["name"],str) or not bonus["name"]
                    or (ident,count) in seen or not opposite[ident]<count<=counts[ident]):
                raise ValueError("Unexpected set threshold")
            seen.add((ident,count))
        scores = row["scores"]
        if (not isinstance(scores,list) or len(scores)!=n or
                not all(type(v) in (float,int) and math.isfinite(v) and v>=0 for v in scores)):
            raise ValueError("Invalid disabled samples")
        return scores

    before = side("lost",baseline,counts_before,counts_after)
    after = side("gained",winner,counts_after,counts_before)
    if not seen:
        return None
    if gear_core.library():
        gain,error,without_gain = gear_core.set_effects(baseline,winner,before,after)
    else:
        without = [b-a for a,b in zip(before,after,strict=True)]
        effects = [(b-a)-off for a,b,off in zip(baseline,winner,without,strict=True)]
        gain = statistics.mean(effects)
        error = statistics.stdev(effects)/math.sqrt(n)
        if not all(map(math.isfinite,(gain,error,statistics.mean(without)))):
            raise ValueError("Non-finite set contribution")
        without_gain = statistics.mean(without)
    return dict(gained=control["gained"]["bonuses"],lost=control["lost"]["bonuses"],
                gain=gain,standardError=error,withoutGain=without_gain,iterations=n,
                controlFights=n*sum(bool(control[k]["bonuses"]) for k in ("lost","gained")))


def missing_threshold(before,after):
    if gear_core.library():
        return gear_core.exchange(22,RULES,(list(before.items()),list(after.items())))
    # A mixed change may contain both implemented and unimplemented bonuses.
    # The comparator only returns implemented ones, so check both directions.
    for key in before.keys() | after.keys():
        low,high = sorted((before[key],after[key]))
        if key == 261 and low < 4 <= high:
            return True
        if any(low<n<=high for n in RULES.get(str(key),{}).get("unsupportedCounts",())):
            return True
    return False


def compare_winners(bundle, player, leaders, baseline, restore, battles, checkpoint):
    original = membership(player.catalog,player.original)
    answers,cache = {},{}
    for label in ("bestDps","bestValue"):
        winner = leaders.get(label)
        if not winner or not winner["changes"]:
            continue
        gear = restore(winner)
        changed = membership(player.catalog,gear)
        if changed==original:
            continue
        if gear not in cache:
            checkpoint()
            if missing_threshold(original,changed):
                answers[label] = dict(unavailable=True)
                continue
            try:
                control = simulate(bundle,player.request,player.original,gear)
                if not any(control[k]["bonuses"] for k in ("lost","gained")):
                    cache[gear] = None
                    continue
                actual, = battles.measure([gear],len(baseline))
                average = gear_core.mean if gear_core.library() else statistics.mean
                if not math.isclose(average(actual),winner["dps"],abs_tol=1e-8,rel_tol=0):
                    raise ValueError("Changed winner during set replay")
                cache[gear] = summarize(control,baseline,actual,original,changed)
            except InterruptedError:
                raise
            except (subprocess.SubprocessError,OSError,ValueError,TypeError,KeyError,OverflowError,RuntimeError):
                # A failed optional comparison must never change a ranked result.
                cache[gear] = dict(unavailable=True)
        if cache[gear]:
            answers[label] = cache[gear]
    return answers
