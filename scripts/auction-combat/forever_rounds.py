"""Private, paid neck window. Never imports shadow logic into a serving worker."""
from collections import Counter
import gzip
import json
from pathlib import Path
import resource
import sys
import time

from forever_control import Meter, MarketCatalog, combat_cpu, demos, digest, market_book, pin_catalog
import gear_core
import market_search
from combat_batches import Battles
from shadow_rounds import leaders, screen, verify, bill


def candidates(native, player):
    gears = [player.original[:1]+(item,)+player.original[2:] for item in native.options[1]]
    priced = [(gear, receipt.price) for gear, receipt in zip(gears, native.receipts(gears), strict=True)
              if receipt.valid and receipt.price]
    priced.sort(key=lambda x: (x[1], x[0]))
    return priced


def probe(binary, player, native, paid):
    selected = [paid[i*(len(paid)-1)//23] for i in range(24)]
    gears, prices = zip(*selected)
    counts = Counter()
    with Meter(binary) as meter:
        battles = Battles(meter, player, None, counts, native)
        base, = battles.measure([player.original], 750)
        full = battles.measure(gears, 750)
    print(json.dumps(dict(reference=leaders(base, full, prices, True),
                          samples=digest(full), calls=sum(meter.calls.values()),
                          fights=sum(meter.fights.values()))), flush=True)
    for pair in range(5):
        for mode in (["standard", "early", "wide"] if pair%2 == 0 else ["wide", "early", "standard"]):
            cpu = combat_cpu()+time.process_time()
            start = time.perf_counter()
            active = list(range(len(gears)))
            rounds = []
            with Meter(binary) as meter:
                battles = Battles(meter, player, None, Counter(), native)
                if not battles.continue_rounds:
                    raise ValueError("No exact continuation")
                for n in ((32,100) if mode == "standard" else (16,32,100)):
                    if len(active)<2:
                        break
                    rounds.append((n,len(active)))
                    subset = [gears[i] for i in active]
                    samples = battles.measure(subset,n)
                    for i, row in zip(active, samples, strict=True):
                        verify(row, full[i], n)
                    if n == 16:
                        battles.prefixes.update(zip(native.canonical(subset), samples, strict=True))
                    rows = [(i,(prices[i],None)) for i in active]
                    kept = gear_core.screen(rows,samples,base,100000000,native.size)
                    if n == 16 and mode == "wide":
                        keep = screen(base,samples,[prices[i] for i in active],n,True,True)
                        active = [active[i] for i in keep]
                    else:
                        active = [i for i,_ in kept]
                if active:
                    rounds.append((750,len(active)))
                    samples = battles.measure([gears[i] for i in active],750)
                    for i, row in zip(active, samples, strict=True):
                        verify(row, full[i], 750)
            elapsed = time.perf_counter()-start
            cost = combat_cpu()+time.process_time()-cpu
            if bill(rounds, True) != sum(meter.fights.values()):
                raise ValueError("Unexpected fight count")
            answer = leaders(base,[full[i] for i in active],[prices[i] for i in active],True)
            print(json.dumps(dict(pair=pair, mode=mode, rounds=rounds, seconds=elapsed, cpu=cost,
                peakKiB=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
                calls=sum(meter.calls.values()), fights=sum(meter.fights.values()),
                leaders=[active[i] if i is not None else None for i in answer])), flush=True)


def main(binary, database, snapshot):
    gear_core.require_library()
    catalog = MarketCatalog.load(database)
    profile = demos()["warrior-fury"]
    profile["raid"]["parties"][0]["players"][0]["equipment"]["items"][1] = {}
    _, player = market_search.combat_player(profile, catalog, None, 750, 3241701)
    with gzip.open(snapshot) as source:
        data = json.load(source)
    with pin_catalog(catalog):
        book = market_book(data, catalog, False, encoded=json.dumps(data, separators=(",", ":")).encode())
        with gear_core.prepare(player, book, [1], 100000000, None) as native:
            paid = candidates(native, player)
            print(json.dumps(dict(size=native.size, paid=len(paid), digest=digest([p for _,p in paid]))), flush=True)
            probe(binary, player, native, paid)


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
