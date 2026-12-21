export type ReplayRow = {
  dps: [number, number];
  delta: number;
  se?: number;
  errors?: [number, number];
};

// Only compare the two sets within one replay row. WoWSims measures paired
// differences. For separate SimC runs the sum bounds SE(B-A) for any correlation.
export function replayUncertainty(row: ReplayRow) {
  const valid = (value: number) => Number.isFinite(value) && value >= 0;
  const paired = row.se !== undefined;
  const errors = row.se !== undefined ? [row.se] : row.errors;
  if (!Number.isFinite(row.delta) || !errors || errors.length !== (paired ? 1 : 2) ||
      !errors.every(valid)) return undefined;
  const margin = 1.96 * errors.reduce((sum, error) => sum + error, 0);
  if (!Number.isFinite(margin)) return undefined;
  return {paired, margin, uncertain: Math.abs(row.delta) <= margin};
}
