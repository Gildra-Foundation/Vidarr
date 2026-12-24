import { gearReceiptRank } from "./auctionGearCore";
import type { AuctionEnhancedRecommendation } from "./auctionGearEnhancementStage";
import type { GearPlanSimulation } from "./auctionGearTypes";
import { compareGearSimulationResults } from "./gearSimulation";

/**
 * Index measured receipts for smaller budgets within one immutable traversal.
 * The caller owns eligibility, snapshot identity, completeness and stock checks.
 * Rebuild after a price refresh, even if the source timestamp hasn't changed.
 * An observed maximum is not a purchase recommendation or a proof of coverage.
 */
export function createAuctionBudgetFrontier(control: GearPlanSimulation, maximumCopper: number) {
  const baseline = { ...control };
  const validCost = (cost: number) => Number.isSafeInteger(cost) && cost >= 0 && cost <= maximumCopper;
  if (!validCost(maximumCopper)) throw new Error("invalid_budget");
  const validScore = (score: GearPlanSimulation) =>
    score.engine === baseline.engine &&
    score.iterations === 750 &&
    score.confidence === baseline.confidence &&
    Number.isFinite(score.dps) &&
    score.dps > 0 &&
    Number.isFinite(score.dpsError) &&
    score.dpsError >= 0;
  if (!validScore(baseline)) throw new Error("invalid_finalist_precision");

  type Entry = { cost: number; row: AuctionEnhancedRecommendation };
  const measured: Entry[] = [],
    confirmed: Entry[] = [];
  function lowerBound(entries: Entry[], cost: number) {
    let lo = 0,
      hi = entries.length;
    while (lo < hi) {
      const mid = lo + Math.floor((hi - lo) / 2);
      if (entries[mid].cost < cost) lo = mid + 1;
      else hi = mid;
    }
    return lo;
  }

  // At each price retain only a strict improvement over all cheaper rows.
  // A new leader can displace an entire interval, including a same-price tie.
  function insert(entries: Entry[], entry: Entry, retain: () => Entry) {
    const i = lowerBound(entries, entry.cost);
    const previous = entries[i]?.cost === entry.cost ? entries[i] : entries[i - 1];
    if (previous && gearReceiptRank(entry.row, previous.row, "dps") >= 0) return;
    let end = i;
    while (end < entries.length && gearReceiptRank(entry.row, entries[end].row, "dps") < 0) end++;
    entries.splice(i, end - i, retain());
  }
  function lookup(entries: Entry[], budget: number) {
    const i = lowerBound(entries, budget);
    const hit = entries[i]?.cost === budget ? entries[i] : entries[i - 1];
    return hit && structuredClone(hit.row);
  }

  let closed = false;
  return {
    observe(row: AuctionEnhancedRecommendation) {
      if (closed) throw new Error("budget_frontier_closed");
      const { configuration, simulation } = row;
      const cost = configuration.totalCopper;
      if (configuration.status !== "priced" || cost === null || !validCost(cost))
        throw new Error("invalid_budget");
      if (!validScore(simulation)) throw new Error("invalid_finalist_precision");
      const comparison = compareGearSimulationResults(baseline, simulation);
      if (comparison.deltaDps <= 0) return;
      const entry = { cost, row: { ...row, comparison } };
      let saved: Entry | undefined;
      const retain = () => (saved ??= structuredClone(entry));
      insert(measured, entry, retain);
      if (comparison.uncertainty.significant) insert(confirmed, entry, retain);
    },
    finish() {
      closed = true;
      return {
        breakpoints: measured.map((r) => r.cost),
        confirmedBreakpoints: confirmed.map((r) => r.cost),
        at(budget: number) {
          if (!validCost(budget)) throw new Error("invalid_budget");
          return { measured: lookup(measured, budget), confirmed: lookup(confirmed, budget) };
        },
      };
    },
  };
}
