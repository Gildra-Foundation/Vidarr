import "server-only";
import { evaluateAuctionEnhancementStage, type AuctionEnhancementStageState } from "../auctionGearEnhancementStage";
import { applyOwnedAuctionGearChanges } from "../auctionGearEnhancedConfiguration";
import { compareGearSimulationResults, prepareGearLoadout } from "../gearSimulation";
import type { AuctionGearEncounter } from "../auctionGearScenarios";
import type { GearPlanSimulation } from "../auctionGearTypes";
import type { GearLoadoutItem } from "../gearCompatibility";
import type { BattleNetCharacter } from "../battleNetCharacters";
import type { BattleNetSimulationSnapshot } from "../battleNetCharacterDetails";
import type { FarmProgress, GearFarmSettings } from "./types";
import type { FarmSimulation } from "./confirmation";
import { describeFarmSet, type FarmFinalist } from "./loadouts";

type Input = {
  contenders: FarmFinalist[]; settings: GearFarmSettings;
  baseline: GearPlanSimulation; simulate: FarmSimulation; encounter: AuctionGearEncounter;
  armory: BattleNetSimulationSnapshot; character: BattleNetCharacter; loadout: GearLoadoutItem[];
  signal: AbortSignal; profileFingerprint: string; progress: (p: FarmProgress) => void;
};
export async function enhanceFarmSet(input: Input) {
  const count = (input.settings.mode === "full" ? 5 : 3) + Math.min(3,input.settings.depth ?? 0);
  const contenders = [...new Map(input.contenders.filter(c=>!c.options.some(o=>o.customization?.enchantId||o.customization?.gemIds?.length)).map(c => [
    JSON.stringify(c.options.map(o => [o.candidate.slotType,o.variantKey,o.offer?.auctionId]).sort()),c])).values()].slice(0,count);
  const pool = [...contenders, undefined];
  const state: AuctionEnhancementStageState = {checkpoints:{}};
  const plans: FarmFinalist[] = [];
  const limit = 12 + 4*Math.min(3,input.settings.depth ?? 0);
  let simulations = 0, checked = 0;
  for (const winner of pool) {
    input.signal.throwIfAborted();
    try {
      const row = await enhanceOne({...input,winner,state,limit,progress:p=>input.progress({...p,completed:simulations+p.completed,total:pool.length*limit})});
      simulations += row.simulations;
      if (!row.unavailable) checked++;
      plans.push(...row.plans);
    } catch { input.signal.throwIfAborted(); }
  }
  return {plans,simulations,checked, status: plans.length ? "applied" as const : checked ? "no_gain" as const : "unavailable" as const};
}

async function enhanceOne(input: Input & {winner?: FarmFinalist; state: AuctionEnhancementStageState; limit: number}) {
  const { armory, character, baseline, settings, winner, signal, loadout } = input;
  if (!settings.budgetGold) throw new Error("invalid_farm_settings");
  const options = winner?.options ?? [];
  const equipment = armory.equipment, specId = armory.activeSpecializationId;
  const budgetCopper = settings.budgetGold * 10000;
  let simulations = 0;
  const result = await evaluateAuctionEnhancementStage({
    finalists: [{ label: "farm", options: options.flatMap(o => o.offer ? [o.offer] : []),
      drops: options.filter(o => !o.offer).map(o => ({candidate:o.candidate, variantKey:o.variantKey})) }],
    equipment, loadout, specId, level: character.level, nativePlayerLevel: character.level,
    faction: character.faction.type, professions: armory.professions, region: character.region,
    engine: baseline.engine, profileFingerprint: input.profileFingerprint, encounter: input.encounter,
    budgetCopper, objective: "dps", baseline, signal, state: input.state, includeObjectiveAlternatives: true,
    selectedSlots: settings.selectedSlots, preview: true, omitNeutralGloveEnchants: true, simulationConcurrency: 2,
    shouldYield: () => simulations >= input.limit,
    simulate: async (selections, child, owned) => {
      const allowed = new Set<string>(settings.selectedSlots);
      const locked = (slot: string) => allowed.size && !allowed.has(slot);
      if (owned?.some(o => locked(o.slotType)) || selections.some(o => locked(o.candidate.slotType))) throw new Error("slot_locked");
      const prepared = prepareGearLoadout({selections, equipment: applyOwnedAuctionGearChanges(equipment, owned ?? []), loadout, specId});
      if (prepared.removedSlots.some(locked)) throw new Error("slot_locked");
      input.progress({ phase: "enhancements", completed: ++simulations, total: input.limit });
      return input.simulate(prepared, child);
    },
  });
  const plans: FarmFinalist[] = [];
  for (const row of result.recommendations) {
    const config = row.configuration;
    if (config.status !== "priced" || config.totalCopper === null || config.totalCopper > budgetCopper ||
        !config.consumables.length || config.consumables.some(c => c.missingQuantity || c.quotedCopper === null)) continue;
    // Paid extras must also beat the same unenhanced set above noise.
    const incremental = compareGearSimulationResults(winner?.measurement ?? baseline, row.simulation);
    if (incremental.deltaDps <= 0 || !incremental.uncertainty.significant) continue;
    const plan = describeFarmSet(options, config.totalCopper, baseline, row.simulation);
    if (plan.deltaDps <= 0 || plan.deltaPercent <= plan.marginPercent) continue;
    plan.consumables = config.consumables.map(c => ({ itemId: c.itemId, kind: c.kind, quantity: c.quantity,
      name: row.consumableNames[c.itemId], priceCopper: c.quotedCopper! }));
    plan.enhancements = config.slots.filter(slot => slot.enchantId || slot.gemIds.some(Boolean)).map(slot => ({
      slotType: slot.slotType, enchant: slot.enchantId ? row.enhancementNames?.enchants[slot.enchantId] ?? String(slot.enchantId) : undefined,
      gems: slot.gemIds.filter(Boolean).map(id => row.enhancementNames?.gems[id] ?? String(id)),
    }));
    plans.push({plan,options,measurement:row.simulation});
  }
  return { plans, simulations, unavailable:result.status === "unavailable" };
}
