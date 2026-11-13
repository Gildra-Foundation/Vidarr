/** Opt-in per-run diagnostics. Keep private; never include account/token data. */
export function createAuctionGearDiagnostics(clock: () => number = () => performance.now()) {
  const started = clock();
  const counters = { discovery: 0, queue: 0, compute: 0, task: 0, aborts: 0, timeouts: 0, steps: 0, cacheHits: 0, errors: 0, comparisons: 0 };
  let firstComparisonMs: number | null = null;
  const failure = (error: unknown) => {
    const name = error && typeof error === "object" && "name" in error ? error.name : "";
    if (name === "TimeoutError") counters.timeouts++;
    else if (name === "AbortError") counters.aborts++;
    else counters.errors++;
  };
  return {
    failure,
    duration(phase: "discovery" | "queue" | "compute" | "task", ms: number) { counters[phase] += Math.max(0, ms); },
    async measure<T>(phase: "discovery" | "queue" | "compute", work: () => Promise<T>): Promise<T> {
      const began = clock();
      try { return await work(); }
      catch (error) { failure(error); throw error; }
      finally { counters[phase] += clock() - began; }
    },
    comparison() { counters.comparisons++; firstComparisonMs ??= clock() - started; },
    step() { counters.steps++; },
    cacheHit() { counters.cacheHits++; },
    snapshot() { return { ...counters, firstComparisonMs, totalMs: clock() - started }; },
  };
}
