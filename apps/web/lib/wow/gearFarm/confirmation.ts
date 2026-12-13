import {boundedMap} from "../gear/boundedMap";
import { fairFarmOrder } from "./fair";
import { auctionWeightEstimator, type AuctionWeightContext } from "../auctionGearWeights";
import type { GearCandidate } from "../gearCandidates";
import type { GearLoadoutItem } from "../gearCompatibility";
import { compareGearSimulationResults, prepareGearLoadout, type GearSimulationScenario } from "../gearSimulation";
import type { GearPlanSimulation } from "../auctionGearPlanner";
import type { FarmActivity, FarmProgress, FarmTarget } from "./types";

export type FarmSimulationOption = {
  copy?:number; customization?:import('../gearSimulation').GearCustomization;
  measurement?: GearPlanSimulation;
  offer?: import("../auctionGearTypes").AuctionGearOption;
  activityId: string;
  target: FarmTarget;
  candidate: GearCandidate;
  variantKey: string;
};
export type FarmSimulation = (prepared: ReturnType<typeof prepareGearLoadout>, signal: AbortSignal) => Promise<GearPlanSimulation>;

/** Compare one obtainable replacement at a time with the unchanged equipped
 * baseline. Gains from separate drops must never be added together. */
export async function confirmFarmImprovements(input: {
  activities: FarmActivity[];
  options: FarmSimulationOption[];
  equipment: Record<string, unknown>;
  loadout: GearLoadoutItem[];
  specId: number;
  characterLevel: number;
  signal: AbortSignal;
  simulate: FarmSimulation;
  onProgress?: (progress: FarmProgress) => void;
  limit?: number; cached?: (prepared:ReturnType<typeof prepareGearLoadout>)=>boolean;
  weightContext?: AuctionWeightContext;
  concurrency?: 1 | 2;
}) {
  // Every proven reward is checked by default; reward discovery has its own
  // bounded coverage. An explicit caller budget must remain visible as partial.
  if (input.limit !== undefined && (!Number.isSafeInteger(input.limit) || input.limit < 1)) {
    throw new Error("invalid_simulation_limit");
  }
  const limit = input.limit ?? input.options.length;
  const access = new Map(input.activities.map(activity => [activity.id, activity.access]));
  const options = [...input.options]
    .filter(option => option.offer || access.get(option.activityId) === "level_condition_met")
    .sort((a, b) => a.target.currentItemLevel - b.target.currentItemLevel ||
      b.candidate.itemLevel - a.candidate.itemLevel || a.candidate.itemId - b.candidate.itemId ||
      a.candidate.slotType.localeCompare(b.candidate.slotType));
  let selected = options.slice(0, limit);
  if (!selected.length) return { simulations: 0, searchLimited: false, engine: "", baselineDps: undefined };
  input.signal.throwIfAborted();
  input.onProgress?.({ phase: "simulating", completed: 0, total: selected.length + 1 });
  const prepare = (option?: FarmSimulationOption) => prepareGearLoadout({
    selections: option ? [option] : [],
    equipment: input.equipment, loadout: input.loadout, specId: input.specId,
  });
  const metadataEngines = new Set(options.map(option => {
    const variant = option.candidate.variants.find(variant => variant.key === option.variantKey);
    if (!variant?.resolution || variant.resolution.requiredLevel > input.characterLevel ||
      variant.itemLevel !== option.target.itemLevel) throw new Error("farm_reward_unverified");
    return variant.resolution.engine;
  }));
  if (metadataEngines.size !== 1) throw new Error("simulation_version_changed");
  const validMeasurement = (result: GearPlanSimulation) => result.confidence === 95 &&
    Number.isFinite(result.dps) && result.dps > 0 && Number.isFinite(result.dpsError) && result.dpsError >= 0 &&
    Number.isSafeInteger(result.iterations) && result.iterations > 0 && result.engine.startsWith("SimulationCraft");
  const baseline = await input.simulate(prepare(), input.signal);
  if (!validMeasurement(baseline)) throw new Error("invalid_simulation_result");
  if (!metadataEngines.has(baseline.engine)) throw new Error("simulation_version_changed");
  const estimate = auctionWeightEstimator(baseline, input.weightContext);
  let weighted = 0;
  if (input.weightContext) {
    const ranked = options.map(option => {
      const score = estimate?.(option);
      if (score !== undefined) weighted++;
      return {option, score:score ?? baseline.dps};
    }).sort((a,b) => b.score - a.score);
    const ordered = fairFarmOrder(ranked.map(row=>row.option), o=>o.activityId, o=>o.target.slotType, options.length);
    let remaining = limit;
    selected = ordered.filter(o=>{
      if (input.cached?.(prepare(o))) return true;
      return remaining-- > 0;
    });
  }
  let simulations = 1;
  let preview:FarmProgress["preview"];
  const check = async (option: FarmSimulationOption) => {
    input.signal.throwIfAborted();
    const result = await input.simulate(prepare(option), input.signal);
    input.signal.throwIfAborted();
    simulations++;
    if (!validMeasurement(result)) {
      throw new Error("invalid_simulation_result");
    }
    if (result.engine !== baseline.engine) throw new Error("simulation_version_changed");
    option.measurement = result;
    const comparison = compareGearSimulationResults(baseline, result);
    // A resolved reward with lower/indeterminate performance is a tested
    // non-upgrade. Only a statistically positive result earns upgrade status.
    Object.assign(option.target, {
      verification: comparison.deltaDps > 0 && comparison.uncertainty.significant ? "simulated" : "not_upgrade",
      deltaDps: comparison.deltaDps,
      deltaPercent: comparison.deltaPercent,
      marginPercent: comparison.uncertainty.marginPercent,
    });
    // A verified single drop is provisional until the combined loadouts finish.
    // Never advertise a purchase before its price and availability are rechecked.
    if(!option.offer&&option.target.verification==="simulated"&&comparison.deltaDps>(preview?.gain??0)){
      preview={name:option.target.name,gain:comparison.deltaDps};
    }
    input.onProgress?.({phase:"simulating",completed:simulations,total:selected.length+1,...(preview?{preview}:{})});
  };
  const width = input.concurrency ?? 1;
  await boundedMap(selected,width,input.signal,check);
  return { baseline, weighted, simulations, searchLimited: selected.length < options.length, engine: baseline.engine, baselineDps: baseline.dps };
}
export const farmSimulationScenario: GearSimulationScenario = "single-target";
