// Service time, not queue age. Hide the estimate when a slow job outlives
// the median rather than promising a countdown that stays at zero.
export function queueSeconds(samples: number[], occupiedMs: number[], position: number) {
  if (samples.length < 3 || !occupiedMs.length || position < 1) return;
  const sorted = [...samples].sort((a,b) => a-b);
  const median = sorted[Math.floor(sorted.length/2)];
  const free = occupiedMs.map(age => median - age).filter(ms => ms > 0);
  if (!free.length) return;
  for (let i=1; i<position; i++) free[free.indexOf(Math.min(...free))] += median;
  return 15 * Math.ceil(Math.min(...free)/15000);
}

export function waitLabel(seconds: number | undefined, ru: boolean) {
  if (!seconds || !Number.isFinite(seconds) || seconds < 0) return "";
  return " · ≈ " + (seconds >= 60 ? Math.ceil(seconds/60) + (ru?" мин":" min") : seconds + (ru?" с":" s"));
}
