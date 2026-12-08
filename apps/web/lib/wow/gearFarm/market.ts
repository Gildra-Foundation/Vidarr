import { fairFarmOrder } from "./fair";
import "server-only";
import { advanceAuctionGearDiscovery, auctionGearDiscoveryCoverage, auctionGearDiscoveryOptions } from "../auctionGearDiscovery";
import { createAuctionGearContextFromSnapshot } from "../auctionGearRunner";
import { auctionGearPurchase } from "../auctionGearPlanner";
import { assertFreshMarket } from "../auctionMarket";
import type { BattleNetCharacter } from "../battleNetCharacters";
import type { BattleNetSimulationSnapshot } from "../battleNetCharacterDetails";
import type { GearFarmInput, GearFarmSettings } from "./types";
import type { FarmSimulationOption } from "./confirmation";
import type { EquippedFarmItem } from "./planner";
import { matchesFarmSpec } from "./drops";
import { prepareFarmSet } from "./loadouts";

export async function discoverFarmMarket(input: GearFarmInput, settings: GearFarmSettings, equipment: EquippedFarmItem[],
  character: BattleNetCharacter, armory: BattleNetSimulationSnapshot, token: string, signal: AbortSignal) {
  if (settings.sources !== "combined" || !settings.budgetGold) throw new Error("market_disabled");
  const full = settings.mode === "full";
  const context = await createAuctionGearContextFromSnapshot({
    characterSlug: input.characterSlug, locale: input.locale, scenario: settings.scenario ?? "single-target",
    budgetCopper: settings.budgetGold * 10000, selectedSlots: settings.selectedSlots, objective: "dps",
  }, character, armory, token, signal, () => {});
  const until = Date.now() + (full ? 90_000 : 25_000);
  await advanceAuctionGearDiscovery(context.discovery, {
    locale: input.locale === "en" ? "en_US" : "ru_RU", region: character.region, characterLevel: character.level,
    token, signal, equipment: armory.equipment, spec: context.specSlug, context: context.discoveryContext,
    selectedSlots: context.input.selectedSlots, shouldYield: () => Date.now() >= until, fullMarket: full, maxSteps: 256,
  });
  assertFreshMarket(context.market);
  const coverage = auctionGearDiscoveryCoverage(context.discovery);
  const options: FarmSimulationOption[] = [];
  const offers = auctionGearDiscoveryOptions(context.discovery).sort((a,b) =>
    b.candidate.itemLevel - a.candidate.itemLevel || a.costCopper - b.costCopper);
  const limit = (full ? 96 : 48) * (1 + (settings.depth ?? 0));
  let limited = !coverage.discoveryComplete || !coverage.dataComplete;
  for (const offer of fairFarmOrder(offers, () => "market", o => o.candidate.slotType, offers.length)) {
    if (options.length >= limit) { limited = true; break; }
    const { candidate, variantKey } = offer;
    if (settings.excludedItems?.includes(offer.candidate.itemId)) continue;
    const current = equipment.find(e => e.slotType === candidate.slotType);
    if (!current) continue;
    const purchase = auctionGearPurchase(offer);
    const ids = { agility: 3, strength: 4, intellect: 5, stragiint: 71, stragi: 72, agiint: 73, strint: 74 };
    const stats = Object.entries(ids).map(([name, id]) => ({ id, alloc: purchase.stats?.[name] ?? 0 }));
    if (!matchesFarmSpec(context.specId, {stats})) continue;
    const option: FarmSimulationOption = { activityId: "auction", offer, candidate, variantKey,
      target: { ...purchase, entityId: candidate.entityId, currentItem: current.presentation, currentItemId: current.itemId,
        currentItemLevel: current.itemLevel, encounterName: "", encounterId: 0, verification: "variant_verified" } };
    try { prepareFarmSet({settings, loadout: context.loadout, equipment: armory.equipment, specId: context.specId}, [option]); }
    catch { limited = true; continue; }
    options.push(option);
  }
  return { options, limited, updatedAt: context.market.sourceUpdatedAt };
}
