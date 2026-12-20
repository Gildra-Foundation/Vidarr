"""Measure the two Forever scoring lanes, then replay identical samples through pipes."""
import argparse
import gzip
import json
from pathlib import Path
import statistics
import subprocess
import sys
import time
from unittest.mock import patch

from combat_batches import Battles, CombatPool, WINDOW
from improvements import market_book
from market_jobs import demos
from market_search import domains, import_request
from player_gear import PlayerGear
from reference_calibrate import Reference
from variants import MarketCatalog


class Replay(Reference):
    """Same pipe transport and Reference.score parser, with pre-recorded replies."""
    def __enter__(self):
        # A separate process for each pipe, like a real CombatPool. Load responses
        # before timing and reject changes to the request order or simulation inputs.
        program = """
import sys
stream = sys.stdin.buffer
rows = [(stream.readline(), stream.readline()) for _ in range(int(stream.readline()))]
print('ready', flush=True)
for line in stream:
    expected, reply = rows.pop(0)
    if line != expected:
        raise RuntimeError('Replay input changed')
    sys.stdout.buffer.write(reply)
    sys.stdout.buffer.flush()
"""
        self.worker = subprocess.Popen([sys.executable, "-c", program], stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE, text=True)
        return self

    def prime(self, rows):
        self.worker.stdin.write(f"{len(rows)}\n")
        for request, samples in rows:
            self.worker.stdin.write(json.dumps(request, separators=(",", ":"), allow_nan=False)+"\n")
            self.worker.stdin.write(json.dumps({"scores": samples}, separators=(",", ":"))+"\n")
        self.worker.stdin.flush()
        if self.worker.stdout.readline().strip() != "ready":
            raise RuntimeError("Replay initialization failed")


def timed(pool, player, gear, iterations):
    counts = dict(batches=0, simulationFights=0, cacheHits=0)
    before = time.process_time_ns()
    start = time.perf_counter_ns()
    result = Battles(pool, player, None, counts).measure(gear, iterations)
    elapsed = (time.perf_counter_ns()-start)/1e6
    cpu = (time.process_time_ns()-before)/1e6
    if counts["simulationFights"] != iterations*len(gear) or counts["batches"] != 1:
        raise RuntimeError("Expected one uncached batch")
    return result, elapsed, cpu


def measure(binary, player, gear, repeats):
    with CombatPool(binary) as real:
        timed(real, player, gear, 32)
        for iterations in (32, 100, 750):
            with patch("combat_batches.Reference", Replay), CombatPool(binary) as replay:
                with patch.object(real, "score_many", wraps=real.score_many) as record:
                    expected, _, _ = timed(real, player, gear, iterations)
                    rows = list(zip(record.call_args.args[0], expected, strict=True))
                for i, lane in enumerate(replay.engines):
                    lane.prime(rows[i::2]*(repeats+1))
                timed(replay, player, gear, iterations)
                real_ms, cpu_ms, replay_ms = [], [], []
                for _ in range(repeats):
                    scores, elapsed, cpu = timed(real, player, gear, iterations)
                    copied, overhead, _ = timed(replay, player, gear, iterations)
                    if scores != expected or copied != scores:
                        raise RuntimeError("Combat samples did not match")
                    real_ms.append(elapsed)
                    cpu_ms.append(cpu)
                    replay_ms.append(overhead)
                print(json.dumps(dict(items=len(gear), iterations=iterations, repeats=repeats,
                                      realMs=statistics.median(real_ms), cpuMs=statistics.median(cpu_ms),
                                      replayMs=statistics.median(replay_ms))), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("database", type=Path)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("repeats must be positive")
    catalog = MarketCatalog.load(args.database)
    with gzip.open(args.snapshot) as stream:
        book = market_book(json.load(stream), catalog, False)
    request = import_request(demos()["warrior-fury"])
    request["simOptions"] = dict(iterations=750, randomSeed="3241701", useLabeledRands=True)
    player = PlayerGear(request, catalog)
    gear = []
    for neck in domains(player, book, [1], 100_000_000)[1]:
        row = player.original[:1]+(neck,)+player.original[2:]
        if player.valid(row) and player.receipt(row, book, 100_000_000) is not None:
            gear.append(row)
        if len(gear) == WINDOW:
            break
    if len(gear) != WINDOW:
        raise ValueError("Not enough affordable necklaces for a full batch")
    measure(args.binary, player, gear, args.repeats)


if __name__ == "__main__":
    main()
