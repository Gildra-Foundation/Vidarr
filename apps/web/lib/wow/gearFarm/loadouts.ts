import {boundedMap} from "../gear/boundedMap";
import {checkBudget,checkScope,confirmedGain} from "../gear/recommendation";
import {retailSlots} from "../gear/slots";
import {setScan} from "./setScan";
import {resourceCost} from "./resources";
import { auctionPlanCost, type GearPlanSimulation } from "../auctionGearPlanner";
import { compareGearSimulationResults, prepareGearLoadout } from "../gearSimulation";
import type { GearLoadoutItem } from "../gearCompatibility";
import type { FarmSimulation, FarmSimulationOption as Option } from "./confirmation";
import type { FarmLoadout, FarmProgress, GearFarmSettings } from "./types";

type Run = {
  scanProfile?: string;
  options: Option[]; baseline: GearPlanSimulation; settings: GearFarmSettings;
  loadout: GearLoadoutItem[]; equipment: Record<string, unknown>; specId: number;
  signal: AbortSignal; simulate: FarmSimulation; progress: (p: FarmProgress) => void;
};
export function farmSetCost(options: Option[], settings: GearFarmSettings) {
  if(settings.vault&&options.length>1)throw new Error("multiple_vault_choices");
  const copies=options.flatMap(o=>o.copy===undefined?[]:[o.copy]);
  if(copies.length!==new Set(copies).size)throw new Error("inventory_copy_reused");
  resourceCost(options.map(o=>o.target),settings);
  const prices = options.flatMap(o => o.offer ? [o.offer] : []);
  if (prices.length && settings.sources !== "combined") throw new Error("market_disabled");
  const cost = auctionPlanCost(prices);
  checkBudget(cost,(settings.budgetGold ?? 0) * 10000);
  return cost;
}

export function prepareFarmSet(input: Pick<Run, "settings" | "loadout" | "equipment" | "specId">, options: Option[]) {
  const costCopper = farmSetCost(options, input.settings);
  const slots = input.settings.selectedSlots ?? retailSlots;
  checkScope("retail",slots,options.map(o=>o.candidate.slotType));
  const prepared = prepareGearLoadout({ ...input, selections: options });
  checkScope("retail",slots,prepared.removedSlots);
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
      ...(o.offer ? { auctionId: o.offer.auctionId, priceCopper: o.offer.costCopper, quantity:o.offer.quantity, variantKey:o.offer.variantKey } : {}) })) };
}

// Keep inventory in the displayed route so its items stay visible. Equipping
// an owned item adds no dungeon visit or auction trip.
function visits(plan: FarmLoadout) {
  let count = Number(plan.costCopper > 0);
  for (const id of plan.route) if (id !== "inventory") count++;
  return count;
}

export function rankFarmSet(a: FarmLoadout, b: FarmLoadout, objective: GearFarmSettings["objective"]) {
  // No guessed probabilities or run lengths. One visit per distinct location,
  // and one trip to the market if any purchases are needed.
  const stops = (set: FarmLoadout) => Math.max(1, visits(set));
  if (objective !== "dps") {
    const efficiency = b.deltaDps / stops(b) - a.deltaDps / stops(a);
    if (efficiency) return efficiency;
  }
  return b.deltaDps - a.deltaDps || a.costCopper - b.costCopper || stops(a) - stops(b);
}

export type FarmFinalist = { options: Option[]; plan: FarmLoadout; measurement: GearPlanSimulation };
// Compare just the two measured leaders. A pairwise "close enough" sort
// comparator would be non-transitive and make the result depend on input order.
function preferOwned(leader: FarmFinalist, owned?: FarmFinalist) {
  if (!owned || leader===owned || leader.measurement.engine!==owned.measurement.engine ||
      leader.measurement.iterations!==owned.measurement.iterations ||
      leader.measurement.confidence!==95 || owned.measurement.confidence!==95) return leader;
  return compareGearSimulationResults(owned.measurement,leader.measurement).uncertainty.significant ? leader : owned;
}
export function selectFarmPlans(input: FarmFinalist[], settings: GearFarmSettings) {
  // Only the first row in each ordering is needed. A DPS tie includes
  // cost and stops, so it also ties on efficiency. Keeping the earlier
  // candidate on ties reproduces the previous stable sorts.
  let first: FarmFinalist | undefined;
  let owned: FarmFinalist | undefined;
  let cheapest: FarmFinalist | undefined;
  let fast: FarmFinalist | undefined;
  let dps: FarmFinalist | undefined;
  for (const row of input) {
    const plan = row.plan;
    if (!(plan.deltaDps > 0 && confirmedGain(plan.deltaPercent, plan.marginPercent))) continue;
    if (!first || rankFarmSet(plan, first.plan, settings.objective) < 0) first = row;
    if (!dps || rankFarmSet(plan, dps.plan, "dps") < 0) dps = row;
    if (!cheapest || (plan.costCopper - cheapest.plan.costCopper || rankFarmSet(plan, cheapest.plan, "dps")) < 0) cheapest = row;
    if (!fast || (visits(plan) - visits(fast.plan) || rankFarmSet(plan, fast.plan, "dps")) < 0) fast = row;
    if (!plan.costCopper && plan.route.length === 1 && plan.route[0] === "inventory" &&
        (!owned || rankFarmSet(plan, owned.plan, "dps") < 0)) owned = row;
  }
  if (!first || !cheapest || !fast || !dps) return {};
  const winner = settings.objective === "dps" ? first : preferOwned(first, owned);
  const cheap = preferOwned(cheapest, owned);
  return { winner, alternatives: {cheap:cheap.plan,fast:fast.plan,dps:dps.plan}, finalists:[...new Set([winner,dps,fast,cheap])] };
}

export async function measureFarmSets(input: Run) {
  const { settings, baseline } = input;
  const measured = input.options.filter(o => ["simulated", "not_upgrade"].includes(o.target.verification))
    .sort((a,b) => Number(b.target.deltaDps) - Number(a.target.deltaDps) || (a.offer?.costCopper ?? 0) - (b.offer?.costCopper ?? 0));
  const gains = measured.filter(o => o.target.verification === "simulated");
  const cap = settings.mode === "full" ? 64 : 16;
  const scan = setScan(measured,settings,baseline,input.scanProfile);
  const plans: FarmFinalist[] = [];
  for (const o of measured) if (o.measurement) {
    const {costCopper} = prepareFarmSet(input,[o]);
    plans.push({options:[o], measurement:o.measurement, plan:describeFarmSet([o],costCopper,baseline,o.measurement)});
  }
  // Hold validated loadouts only for this batch. The simulation can use the
  // same selection and price without rebuilding the equipment a second time.
  type Proposal = { options: Option[] } & ReturnType<typeof prepareFarmSet>;
  const proposals = new Map<string, Proposal>();
  const prepareProposal = (options: Option[]): Proposal | undefined => {
    try { return { options, ...prepareFarmSet(input, options) }; }
    catch { return undefined; }
  };
  // Reconstitute earlier finalists from today's options, never stored prices.
  // The simulation cache supplies the measurement, or we measure it again.
  for (const rows of scan.previous) {
    const proposal = prepareProposal(rows);
    if (!proposal) continue;
    proposals.set(scan.key(rows), proposal);
  }
  const carried = scan.resumed ? proposals.size : 0;
  const propose = (options: Option[]) => {
    if (!options.length || (options.length === 1 && options[0].measurement)) return;
    if (settings.vault && options.length !== 1) return;
    const key = scan.key(options);
    if (proposals.has(key) || proposals.size >= cap) return;
    const proposal = prepareProposal(options);
    if (proposal) proposals.set(key, proposal);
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
  if (!scan.resumed) {
    if (settings.vault) for (const option of gains) propose([option]);
    const best = greedy(gains);
    propose(best);
    if (gains.length) propose([gains[0]]);
    if (!settings.vault) {
      if (gains.some(o => o.offer)) {
        propose(greedy(gains.filter(o => !o.offer)));
        propose(greedy([...gains].sort((a,b) => (a.offer?.costCopper ?? 0) - (b.offer?.costCopper ?? 0))));
      }
      // A positive but noisy single swap may become significant in a
      // complete loadout. Measure it, never count its estimated gain.
      const positive = measured.filter(o=>Number(o.target.deltaDps)>0);
      if (positive.length>gains.length) {
        propose(greedy(positive));
        propose(greedy(positive,best));
        propose(greedy(positive.filter(o=>!o.offer)));
      }
      // Active trinket order can change cooldown usage. Verify both orders
      // in the surrounding set, using only independently eligible options.
      const complete = greedy(positive);
      const trinkets = complete.filter(o=>o.candidate.slotType==="TRINKET_1" || o.candidate.slotType==="TRINKET_2");
      if(trinkets.length===2 && trinkets[0].variantKey!==trinkets[1].variantKey) {
        const flipped = trinkets.map(t=>measured.find(o=>o.candidate.slotType!==t.candidate.slotType &&
          trinkets.some(other=>other.candidate.slotType===o.candidate.slotType) &&
          o.activityId===t.activityId && o.candidate.itemId===t.candidate.itemId && o.variantKey===t.variantKey &&
          o.offer?.auctionId===t.offer?.auctionId && o.copy===t.copy));
        if(flipped.every((o):o is Option=>!!o)) propose([...complete.filter(o=>!trinkets.includes(o)),...flipped]);
      }
      // A low solo score can hide a proc combination. Reserve a bounded
      // part of the first page for distinct pairs without unrelated gains.
      const pairStart = proposals.size;
      for (const [left,right] of [["TRINKET_1","TRINKET_2"],["FINGER_1","FINGER_2"],["MAIN_HAND","OFF_HAND"]]) {
        const pool = (slot:string) => measured.filter(o=>o.candidate.slotType===slot).slice(0,4);
        const a = pool(left), b = pool(right);
        const before = proposals.size;
        for (const x of a) for (const y of b) {
          if (proposals.size-before >= 2 || proposals.size-pairStart >= cap/4) break;
          propose([x,y]);
        }
      }
      // Count surviving worn pieces. Test both a threshold by itself and a
      // complete setup that keeps the matching worn slots.
      const worn = (input.equipment.equipped_items ?? []) as {slot?:{type:string}; set?: {item_set?: {id:number}}}[];
      for (const id of new Set(measured.map(o => o.candidate.constraints.setId).filter(Boolean))) {
        const keep = new Set(worn.filter(e => e.set?.item_set?.id === id).map(e => e.slot?.type));
        const pool = measured.filter(o => o.candidate.constraints.setId === id && !keep.has(o.candidate.slotType));
        const pieces = greedy(pool);
        for (const threshold of [2,4]) {
          const needed = threshold - keep.size;
          if (needed <= 0 || needed > pieces.length) continue;
          const matching = pieces.slice(0,needed);
          propose(matching);
          propose(greedy(gains.filter(o => !keep.has(o.candidate.slotType)), matching));
        }
        propose(greedy(gains,greedy(measured.filter(o => o.candidate.constraints.setId === id))));
      }
      for (const id of new Set(gains.map(o => o.activityId))) propose(greedy(gains.filter(o => o.activityId === id)));
      const pools = [...new Set(measured.map(o=>o.candidate.slotType))].map(slot=>measured.filter(o=>o.candidate.slotType===slot));
      // Try simultaneous swaps before spending the rest on single changes.
      for (let i=0;i<pools.length && proposals.size < cap/2;i++) {
        for (let j=i+1;j<pools.length && proposals.size < cap/2;j++) {
          const pair = [pools[i].find(o=>!best.includes(o)),pools[j].find(o=>!best.includes(o))];
          if (pair[0] && pair[1]) propose(greedy(gains,[pair[0],pair[1]]));
        }
      }
      for (const option of measured) {
        if (proposals.size >= cap) break;
        if (!best.includes(option)) propose(greedy(gains,[option]));
      }
      for (const option of best) propose(best.filter(o=>o!==option));
    }
  }
  if (!scan.resumed) for (const {options} of proposals.values()) scan.seed(options);
  // Bound validation work even if long stretches violate a shared budget.
  // Leave the first unprocessed valid position for the next request.
  for (let examined=0; scan.more && examined<2048; examined++) {
    input.signal.throwIfAborted();
    const rows=scan.take();
    if (!rows) continue;
    const proposal = prepareProposal(rows);
    if (!proposal) continue;
    if (proposals.size-carried>=cap) {scan.rewind();break;}
    proposals.set(scan.key(rows), proposal);
  }
  const jobs = [...proposals.values()];

  let completed = 0;
  const run = async ({ options, prepared, costCopper }: Proposal) => {
    input.signal.throwIfAborted();
    const measurement = await input.simulate(prepared, input.signal);
    const plan = describeFarmSet(options, costCopper, baseline, measurement);
    input.progress({ phase: "sets", completed: ++completed, total: jobs.length });
    return {options,plan,measurement};
  };
  plans.push(...await boundedMap(jobs,2,input.signal,run));
  const ranked = selectFarmPlans(plans,settings);
  const contenders = [...new Set([...(ranked.finalists ?? []), ...plans.sort((a,b)=>b.plan.dps-a.plan.dps)])];
  const checked = scan.checked + jobs.filter(({options})=>options.length>1).length - carried;
  // Advance only after the caller has finished the entire job successfully.
  const save = (survivors:FarmFinalist[]) => {
    input.signal.throwIfAborted();
    const keep = new Set([...(ranked.finalists ?? []), ...contenders.slice(0,8), ...survivors]);
    scan.save(checked,[...keep].map(row=>row.options));
  };
  return { ...ranked, plans, contenders, simulations: completed, limited:scan.more, checked, save };
}
