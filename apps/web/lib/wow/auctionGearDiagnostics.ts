/** Opt-in per-run diagnostics. Keep private; never include account/token data. */
export function createAuctionGearDiagnostics(clock: () => number = () => performance.now()) {
  const started = clock();
  const counters = { discovery: 0, queue: 0, compute: null as number | null, workerQueue: null as number | null, simulation: 0, candidates: 0, simulations: 0, task: 0, aborts: 0, timeouts: 0, steps: 0, cacheHits: 0, errors: 0, comparisons: 0 };
  let firstComparisonMs: number | null = null;
  const failure = (error: unknown) => {
    const name = error && typeof error === "object" && "name" in error ? error.name : "";
    if (name === "TimeoutError") counters.timeouts++;
    else if (name === "AbortError") counters.aborts++;
    else counters.errors++;
  };
  return {
    failure,
    duration(phase: "discovery" | "queue" | "compute" | "simulation" | "task", ms: number) { counters[phase] = (counters[phase] ?? 0) + Math.max(0, ms); },
    async measure<T>(phase: "discovery" | "queue" | "compute" | "simulation", work: () => Promise<T>): Promise<T> {
      const began = clock();
      try { return await work(); }
      catch (error) { failure(error); throw error; }
      finally { counters[phase] = (counters[phase] ?? 0) + clock() - began; }
    },
    /** Only pass headers from the configured trusted worker, never client input. */
    workerTiming(header: string | null | undefined) {
      if (!header || header.length > 4096) return;
      for (const metric of header.split(",")) {
        const match = /^\s*(queue|native)\s*;\s*dur=([0-9]+(?:\.[0-9]+)?)\s*$/.exec(metric);
        if (!match) continue;
        const value = Number(match[2]);
        if (!Number.isFinite(value)) continue;
        const key = match[1] === "native" ? "compute" : "workerQueue";
        counters[key] = (counters[key] ?? 0) + value;
      }
    },
    candidates(count = 1) { counters.candidates += count; },
    candidate(count = 1) { counters.candidates += count; },
    simulation() { counters.simulations++; },
    comparison() { counters.comparisons++; firstComparisonMs ??= clock() - started; },
    step() { counters.steps++; },
    cacheHit() { counters.cacheHits++; },
    snapshot() { return { ...counters, firstComparisonMs, totalMs: clock() - started }; },
  };
}
