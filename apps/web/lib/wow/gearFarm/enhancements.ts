import "server-only";
import { evaluateAuctionEnhancementStage } from "../auctionGearEnhancementStage";
import { applyOwnedAuctionGearChanges } from "../auctionGearEnhancedConfiguration";
import { compareGearSimulationResults, prepareGearLoadout } from "../gearSimulation";
import type { AuctionGearEncounter } from "../auctionGearScenarios";
import type { GearPlanSimulation } from "../auctionGearTypes";
import type { GearLoadoutItem } from "../gearCompatibility";
import type { BattleNetCharacter } from "../battleNetCharacters";
import type { BattleNetSimulationSnapshot } from "../battleNetCharacterDetails";
import type { FarmLoadout, FarmProgress, GearFarmSettings } from "./types";
import type { FarmSimulation, FarmSimulationOption } from "./confirmation";
import { describeFarmSet, rankFarmSet } from "./loadouts";

export async function enhanceFarmSet(input: {
  winner?: { options: FarmSimulationOption[]; plan: FarmLoadout; measurement: GearPlanSimulation }; settings: GearFarmSettings;
  baseline: GearPlanSimulation; simulate: FarmSimulation; encounter: AuctionGearEncounter;
  armory: BattleNetSimulationSnapshot; character: BattleNetCharacter; loadout: GearLoadoutItem[];
  signal: AbortSignal; profileFingerprint: string; progress: (p: FarmProgress) => void;
}) {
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
    budgetCopper, objective: "dps", baseline, signal, state: { checkpoints: {} },
    selectedSlots: settings.selectedSlots, preview: true, omitNeutralGloveEnchants: true, simulationConcurrency: 2,
    shouldYield: () => simulations >= 12,
    simulate: async (selections, child, owned) => {
      const allowed = new Set<string>(settings.selectedSlots);
      const locked = (slot: string) => allowed.size && !allowed.has(slot);
      if (owned?.some(o => locked(o.slotType)) || selections.some(o => locked(o.candidate.slotType))) throw new Error("slot_locked");
      const prepared = prepareGearLoadout({selections, equipment: applyOwnedAuctionGearChanges(equipment, owned ?? []), loadout, specId});
      if (prepared.removedSlots.some(locked)) throw new Error("slot_locked");
      input.progress({ phase: "enhancements", completed: ++simulations, total: 12 });
      return input.simulate(prepared, child);
    },
  });
  for (const row of result.recommendations) {
    const config = row.configuration;
    if (config.status !== "priced" || config.totalCopper === null || config.totalCopper > budgetCopper ||
        !config.consumables.length || config.consumables.some(c => c.missingQuantity || c.quotedCopper === null)) continue;
    // Paid extras must also beat the same unenhanced set above noise.
    const incremental = compareGearSimulationResults(winner?.measurement ?? baseline, row.simulation);
    if (incremental.deltaDps <= 0 || !incremental.uncertainty.significant) continue;
    const plan = describeFarmSet(options, config.totalCopper, baseline, row.simulation);
    if (plan.deltaDps <= 0 || plan.deltaPercent <= plan.marginPercent ||
        (winner && rankFarmSet(plan, winner.plan, settings.objective) >= 0)) continue;
    plan.consumables = config.consumables.map(c => ({ itemId: c.itemId, kind: c.kind, quantity: c.quantity,
      name: row.consumableNames[c.itemId], priceCopper: c.quotedCopper! }));
    plan.enhancements = config.slots.filter(slot => slot.enchantId || slot.gemIds.some(Boolean)).map(slot => ({
      slotType: slot.slotType, enchant: slot.enchantId ? row.enhancementNames?.enchants[slot.enchantId] ?? String(slot.enchantId) : undefined,
      gems: slot.gemIds.filter(Boolean).map(id => row.enhancementNames?.gems[id] ?? String(id)),
    }));
    return { plan, simulations, status: "applied" as const };
  }
  return { simulations, status: result.status === "unavailable" ? "unavailable" as const : "no_gain" as const };
}
