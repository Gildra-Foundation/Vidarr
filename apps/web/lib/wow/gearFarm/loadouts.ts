import { auctionPlanCost, type GearPlanSimulation } from "../auctionGearPlanner";
import { compareGearSimulationResults, prepareGearLoadout } from "../gearSimulation";
import type { GearLoadoutItem } from "../gearCompatibility";
import type { FarmSimulation, FarmSimulationOption as Option } from "./confirmation";
import type { FarmLoadout, FarmProgress, GearFarmSettings } from "./types";

type Run = {
  options: Option[]; baseline: GearPlanSimulation; settings: GearFarmSettings;
  loadout: GearLoadoutItem[]; equipment: Record<string, unknown>; specId: number;
  signal: AbortSignal; simulate: FarmSimulation; progress: (p: FarmProgress) => void;
};
export function farmSetCost(options: Option[], settings: GearFarmSettings) {
  const prices = options.flatMap(o => o.offer ? [o.offer] : []);
  if (prices.length && settings.sources !== "combined") throw new Error("market_disabled");
  const cost = auctionPlanCost(prices);
  if (cost > (settings.budgetGold ?? 0) * 10000) throw new Error("over_budget");
  return cost;
}

export function prepareFarmSet(input: Pick<Run, "settings" | "loadout" | "equipment" | "specId">, options: Option[]) {
  const costCopper = farmSetCost(options, input.settings);
  const slots = new Set<string>(input.settings.selectedSlots);
  const inScope = (slot: string) => !slots.size || slots.has(slot);
  if (options.some(o => !inScope(o.candidate.slotType))) throw new Error("slot_locked");
  const prepared = prepareGearLoadout({ ...input, selections: options });
  if (prepared.removedSlots.some(slot => !inScope(slot))) throw new Error("slot_locked");
  return { prepared, costCopper };
}

export function describeFarmSet(options: Option[], costCopper: number, baseline: GearPlanSimulation, measurement: GearPlanSimulation): FarmLoadout {
  if (measurement.engine !== baseline.engine || measurement.iterations !== baseline.iterations ||
      measurement.confidence !== 95 || !(measurement.dps > 0) || !Number.isFinite(measurement.dps) ||
      !Number.isFinite(measurement.dpsError) || measurement.dpsError < 0) throw new Error("invalid_simulation_result");
  const result = compareGearSimulationResults(baseline, measurement);
  const route = [...new Set(options.filter(o => !o.offer).map(o => o.activityId))];
  return { route, costCopper, deltaDps: result.deltaDps, deltaPercent: result.deltaPercent,
    marginPercent: result.uncertainty.marginPercent, dps: measurement.dps,
    items: options.map(o => ({ activityId: o.activityId, target: o.target,
      ...(o.offer ? { auctionId: o.offer.auctionId, priceCopper: o.offer.costCopper } : {}) })) };
}

export function rankFarmSet(a: FarmLoadout, b: FarmLoadout, objective: GearFarmSettings["objective"]) {
  // No guessed probabilities or run lengths. One visit per distinct location,
  // and one trip to the market if any purchases are needed.
  const stops = (set: FarmLoadout) => Math.max(1, set.route.length + Number(set.costCopper > 0));
  if (objective !== "dps") {
    const efficiency = b.deltaDps / stops(b) - a.deltaDps / stops(a);
    if (efficiency) return efficiency;
  }
  return b.deltaDps - a.deltaDps || a.costCopper - b.costCopper || stops(a) - stops(b);
}

export async function measureFarmSets(input: Run) {
  const { settings, baseline } = input;
  const measured = input.options.filter(o => ["simulated", "not_upgrade"].includes(o.target.verification))
    .sort((a,b) => Number(b.target.deltaDps) - Number(a.target.deltaDps) || (a.offer?.costCopper ?? 0) - (b.offer?.costCopper ?? 0));
  const gains = measured.filter(o => o.target.verification === "simulated");
  const cap = settings.mode === "full" ? 64 : 14;
  const proposals = new Map<string, Option[]>();
  let limited = false;
  const propose = (options: Option[]) => {
    if (!options.length) return;
    if (settings.vault && options.length !== 1) return;
    const key = JSON.stringify(options.map(o => [o.activityId, o.candidate.slotType, o.variantKey, o.offer?.auctionId]).sort());
    if (proposals.has(key)) return;
    if (proposals.size >= cap) { limited = true; return; }
    try { prepareFarmSet(input, options); } catch { return; }
    proposals.set(key, options);
  };
  const greedy = (pool: Option[], initial: Option[] = []) => {
    const picks = [...initial];
    for (const option of pool) {
      if (picks.some(o => o.candidate.slotType === option.candidate.slotType)) continue;
      try { prepareFarmSet(input, [...picks, option]); } catch { continue; }
      picks.push(option);
    }
    return picks;
  };
  if (settings.vault) for (const option of gains) propose([option]);
  const best = greedy(gains);
  propose(best);
  if (gains.length) propose([gains[0]]);
  const places = [...new Set(gains.map(o => o.activityId))];
  for (const id of places) propose(greedy(gains.filter(o => o.activityId === id)));
  if (gains.some(o => o.offer)) propose(greedy(gains.filter(o => !o.offer)));
  // Try alternatives in context, including individually inconclusive items
  // and paired set pieces. Every reported gain comes from a complete loadout.
  for (const id of new Set(measured.map(o => o.candidate.constraints.setId).filter(Boolean))) {
    const pieces = greedy(measured.filter(o => o.candidate.constraints.setId === id));
    if (pieces.length > 1) propose(greedy(gains, pieces));
  }
  for (const option of measured) {
    if (best.includes(option)) continue;
    propose(greedy(gains, [option]));
    if (limited) break;
  }
  const jobs = [...proposals.values()];
  const plans: { options: Option[]; plan: FarmLoadout; measurement: GearPlanSimulation }[] = [];
  let completed = 0;
  const run = async (options: Option[]) => {
    input.signal.throwIfAborted();
    const { prepared, costCopper } = prepareFarmSet(input, options);
    const measurement = await input.simulate(prepared, input.signal);
    const plan = describeFarmSet(options, costCopper, baseline, measurement);
    if (plan.deltaDps > 0 && plan.deltaPercent > plan.marginPercent) plans.push({ options, plan, measurement });
    input.progress({ phase: "sets", completed: ++completed, total: jobs.length });
  };
  for (let i=0; i<jobs.length; i+=2) await Promise.all(jobs.slice(i,i+2).map(run));
  plans.sort((a,b) => rankFarmSet(a.plan,b.plan,settings.objective));
  return { winner: plans[0], simulations: completed, limited: limited || new Set(measured.map(o => o.candidate.slotType)).size > 1 };
}
