import {rotationSwap} from "./gear/rotationSwaps";
import { gearNumbers } from "./auctionGearCore";
import type { AuctionEnhancedRecommendation } from "./auctionGearEnhancementStage";
import type { AuctionGearAssemblyResult, AuctionGearComparison, AuctionGearObjective, AuctionGearPurchase } from "./auctionGearTypes";
import { auctionGearEncounterMatches, type AuctionGearEncounter } from "./auctionGearScenarios";
import { parseAuctionGearSlots } from "./auctionGearSelection";
import { parseAuctionGearEnhancementMode, type AuctionGearEnhancementMode } from "./auctionGearEnhancementMode";

export function auctionGearResultMatchesIntent(intent: { budgetGold: string; objective: AuctionGearObjective; selectedSlots: readonly string[]; scenario: string;
  enhancementMode?: AuctionGearEnhancementMode; fightLengthSeconds?: number; targets?: number; compareScenarios?: AuctionGearEncounter[] }, result: { budgetCopper: number; objective?: AuctionGearObjective;
  enhancementMode?: AuctionGearEnhancementMode; selectedSlots: readonly string[]; scenario: string; fightLengthSeconds?: number; targets?: number; compareScenarios?: AuctionGearEncounter[] }) {
  const expectedSlots = new Set(intent.selectedSlots), actualSlots = new Set<string>(parseAuctionGearSlots(result.selectedSlots));
  return Number(intent.budgetGold) === result.budgetCopper / 10000 && intent.objective === (result.objective ?? "dps") &&
    parseAuctionGearEnhancementMode(intent.enhancementMode) === parseAuctionGearEnhancementMode(result.enhancementMode) &&
    auctionGearEncounterMatches(intent, result) && expectedSlots.size === actualSlots.size && [...expectedSlots].every(slot => actualSlots.has(slot));
}

/** Every number and purchase in the primary result belongs to this one candidate. */
export type AuctionGearResult = {
  key: string;
  kind: "enhanced" | "items";
  purchases: AuctionGearPurchase[];
  comparison: AuctionGearComparison;
  itemsCopper: number;
  gemsCopper: number | null;
  enchantsCopper: number | null;
  totalCopper: number | null;
  remainingCopper: number | null;
  significant: boolean;
  fullyEnhanced: boolean;
  removedSlots: string[];
  enhancement?: AuctionEnhancedRecommendation;
  unresolvedCheaperKey?: string;
  verifiedFor?: AuctionGearObjective[];
  preferredFinalist?: boolean;
  preferredValueFinalist?: boolean;
};
const signature = (purchases: AuctionGearPurchase[]) => JSON.stringify(purchases.map(p => [p.slotType, p.auctionId, p.variantKey]).sort());
const subtotal = (rows: { quotedCopper: number | null }[]) => rows.some(row => row.quotedCopper === null)
  ? null : rows.reduce((sum, row) => sum + row.quotedCopper!, 0);
const significant = (comparison: AuctionGearComparison) => comparison.deltaDps > 0 && comparison.uncertainty.significant;

export function auctionGearResults(assembly: AuctionGearAssemblyResult): AuctionGearResult[] {
  const results: AuctionGearResult[] = [];
  const recheck = assembly.enhancementOptimization?.finalistRecheck;
  const valueKey = assembly.enhancementOptimization?.complete && assembly.enhancementOptimization.traversal === "exhaustive"
    ? assembly.enhancementOptimization.verifiedValueKey : undefined;
  const verifiedObjectives = assembly.enhancementOptimization?.complete && assembly.enhancementOptimization.traversal === "exhaustive"
    ? assembly.enhancementOptimization.verifiedObjectives : undefined;
  const checked = (key: string) => key === verifiedObjectives?.dps || key === verifiedObjectives?.value || key === valueKey || recheck?.keys.includes(key);
  const rechecked = assembly.enhancementOptimization?.recommendations.filter(row => checked(row.configuration.key)) ?? [];
  const preciseKeys = new Map<string, string>();
  const exactEnhancements = assembly.enhancementOptimization?.traversal === "exhaustive";
  for (const plan of [assembly.bestConfirmed, assembly.bestValueConfirmed, assembly.bestDpsConfirmed, assembly]) {
    if (!plan || assembly.marketFinalized) continue;
    const key = `items:${signature(plan.purchases)}`;
    if (results.some(result => result.key === key)) continue;
    const equipmentTotal = (assembly.enhancementMode === "equipment" || exactEnhancements) && Number.isSafeInteger(plan.spentCopper) &&
      plan.spentCopper >= 0 && plan.spentCopper <= assembly.budgetCopper ? plan.spentCopper : null;
    const refined = rechecked.find(row => !row.configuration.consumables.length && !row.configuration.ownedChanges?.length && signature(row.purchases) === signature(plan.purchases));
    if (refined) preciseKeys.set(refined.configuration.key, key);
    const comparison = refined?.comparison ?? plan.comparison;
    results.push({ key, kind: "items", purchases: plan.purchases, comparison,
      itemsCopper: plan.spentCopper, gemsCopper: equipmentTotal === null ? null : 0, enchantsCopper: equipmentTotal === null ? null : 0,
      totalCopper: equipmentTotal, remainingCopper: equipmentTotal === null ? null : assembly.budgetCopper - equipmentTotal,
      significant: significant(comparison), fullyEnhanced: false, removedSlots: plan.removedSlots });
  }
  for (const enhancement of assembly.enhancementOptimization?.recommendations ?? []) {
    const configuration = enhancement.configuration;
    const gemsCopper = subtotal(configuration.consumables.filter(row => row.kind === "gem"));
    const enchantsCopper = subtotal(configuration.consumables.filter(row => row.kind === "enchant"));
    // A partial/unverified quote must never turn into an affordable shopping promise.
    const totalCopper = configuration.status === "priced" && configuration.totalCopper !== null && gemsCopper !== null && enchantsCopper !== null &&
      configuration.totalCopper === configuration.itemsCopper + gemsCopper + enchantsCopper && configuration.totalCopper <= assembly.budgetCopper
      ? configuration.totalCopper : null;
    const original = [assembly.bestConfirmed, assembly.bestValueConfirmed, assembly.bestDpsConfirmed, assembly].find(plan => plan && signature(plan.purchases) === signature(enhancement.purchases));
    if (preciseKeys.has(configuration.key)) continue;
    if (checked(configuration.key)) preciseKeys.set(configuration.key, `enhanced:${configuration.key}`);
    if (exactEnhancements && original && configuration.consumables.length === 0 &&
        totalCopper === original.spentCopper && enhancement.comparison.candidateDps === original.comparison.candidateDps) continue;
    results.push({ key: `enhanced:${configuration.key}`, kind: "enhanced", purchases: enhancement.purchases,
      comparison: enhancement.comparison, itemsCopper: configuration.itemsCopper, gemsCopper, enchantsCopper,
      totalCopper, remainingCopper: totalCopper === null ? null : assembly.budgetCopper - totalCopper,
      significant: significant(enhancement.comparison), fullyEnhanced: configuration.fullyEnhanced,
      removedSlots: enhancement.removedSlots ?? original?.removedSlots ?? [], enhancement });
  }
  if (verifiedObjectives) for (const objective of ["dps", "value"] as const) {
    const winner = results.find(result => result.key === preciseKeys.get(verifiedObjectives[objective]));
    if (winner && winner.totalCopper !== null) (winner.verifiedFor ??= []).push(objective);
  }
  const value = valueKey && results.find(row => row.key === preciseKeys.get(valueKey));
  if (value && value.totalCopper !== null && value.significant) value.preferredValueFinalist = true;
  if (recheck) {
    const checkedResult = (key: string) => results.find(row => row.key === preciseKeys.get(key));
    const tied = (recheck.indistinguishableKeys ?? (recheck.significant ? [] : recheck.keys))
      .map(checkedResult).filter((row): row is AuctionGearResult => Boolean(row && row.totalCopper !== null));
    const preferred = recheck.preferredKey ? checkedResult(recheck.preferredKey) :
      [...tied].sort((a, b) => a.totalCopper! - b.totalCopper!)[0];
    if (preferred) {
      if (recheck.preferredKey) preferred.preferredFinalist = true;
      for (const row of tied) if (row.totalCopper! > preferred.totalCopper!) row.unresolvedCheaperKey = preferred.key;
    }
  }
  const visible = assembly.marketFinalized ? results.filter(row => (row.enhancement?.simulation.iterations === 750 || row.enhancement?.simulation.iterations === 2000) &&
    row.significant && row.totalCopper !== null && assembly.discoveryComplete === true) : results;
  if (assembly.displayRanks) views.set(visible,assembly.displayRanks);
  return visible;
}

type DisplayRanks = NonNullable<AuctionGearAssemblyResult["displayRanks"]>;
const views = new WeakMap<readonly AuctionGearResult[],DisplayRanks>();

/** Rank only the public rows, after deduplicating equipment and exact receipts.
 * Existing persisted jobs get a fresh projection at the response boundary. */
function displayRanks(results: readonly AuctionGearResult[]): DisplayRanks {
  const view = views.get(results);
  if (view) return view;
  const ids = new Map(results.map((row,i)=>[row.key,i]));
  const facts = new Float64Array(10*results.length);
  let p = 0;
  for (const row of results) {
    facts[p++] = row.comparison.deltaDps;
    facts[p++] = row.itemsCopper;
    facts[p++] = row.totalCopper ?? -1;
    facts[p++] = Number(row.kind === "items");
    facts[p++] = Number(!!row.significant);
    facts[p++] = Number(!!row.fullyEnhanced);
    facts[p++] = Number(!!row.verifiedFor?.includes("dps")) + 2*Number(!!row.verifiedFor?.includes("value"));
    facts[p++] = Number(!!row.preferredFinalist);
    facts[p++] = Number(!!row.preferredValueFinalist);
    facts[p++] = row.unresolvedCheaperKey ? ids.get(row.unresolvedCheaperKey) ?? -1 : -1;
  }
  const [dps,value,paidDps,paidValue] = gearNumbers(90,facts,[],4);
  return [dps,value,paidDps,paidValue];
}

export function withAuctionGearDisplay<T extends AuctionGearAssemblyResult>(assembly: T): T {
  const results = auctionGearResults({...assembly,displayRanks:undefined});
  return {...assembly,displayRanks:displayRanks(results)};
}

export function recommendedAuctionGearResult(results: AuctionGearResult[], objective: AuctionGearObjective): AuctionGearResult | undefined {
  return results[displayRanks(results)[objective === "dps" ? 0 : 1]];
}

/** Different physical copies of one loadout are a single shopping suggestion. */
export function auctionGearLoadoutComparison(results: readonly AuctionGearResult[]): { value: AuctionGearResult; dps: AuctionGearResult } | null {
  const [,,d,v] = displayRanks(results);
  const value = results[v], dps = results[d];
  if (!value || !dps || value.key === dps.key) return null;
  const loadout = (result: AuctionGearResult) => JSON.stringify([
    result.purchases.map(item => [item.slotType, item.itemId, item.variantKey]).sort(),
    result.enhancement?.configuration.slots.map(slot => [slot.slotType, slot.variantKey, slot.enchantId, slot.gemIds]).sort() ?? [],
  ]);
  return loadout(value) === loadout(dps) ? null : { value, dps };
}

// Compare the same recommendation as the shopping list, including improvements on owned gear.
export function auctionRotationReading(assembly: AuctionGearAssemblyResult) {
  const winner = recommendedAuctionGearResult(auctionGearResults(assembly), assembly.objective ?? "dps");
  const baseline = winner?.comparison.baselineDps ?? assembly.comparison.baselineDps;
  const enhancement = winner?.enhancement;
  return {
    baseline,
    dps: winner?.comparison.candidateDps ?? baseline,
    cost: winner?.totalCopper ?? 0,
    margin: winner?.comparison.uncertainty.marginDps,
    confidence: winner?.comparison.confidence,
    changes: winner ? [
      ...winner.purchases.map(p => rotationSwap(p.slotType,p.name+" ("+p.itemLevel+")","item",p.itemId,p.variantKey,p.itemLevel)),
      ...winner.removedSlots.map(s => rotationSwap(s,"—","removed")),
      ...enhancement?.configuration.consumables.map(c =>
        rotationSwap("",c.quantity+" × "+(enhancement.consumableNames[c.itemId] || "#"+c.itemId),"supply",c.itemId,c.quantity)) ?? [],
      ...enhancement?.configuration.slots.filter(s => s.enchantId || s.gemIds.some(Boolean)).map(s =>
        rotationSwap(s.slotType,[
          s.enchantId && (enhancement.enhancementNames?.enchants[s.enchantId] || "#"+s.enchantId),
          ...s.gemIds.filter(Boolean).map(id=>enhancement.enhancementNames?.gems[id] || "#"+id)
        ].filter(Boolean).join(" · "),"enhancement",s.enchantId,s.gemIds)) ?? [],
    ] : [],
  };
}

/** These are equipment assignments, including rejected purchases. They say
 * nothing about the number of gems, enchants or simulations still to run. */
export function marketTraversalProgress(assembly?: AuctionGearAssemblyResult | null) {
  const progress = assembly?.enhancementOptimization?.marketProgress;
  if (!assembly?.marketFinalized || !assembly.discoveryComplete || !progress) return;
  const valid = (value: string) => typeof value === "string" && /^(0|[1-9]\d{0,160})$/.test(value);
  if (!valid(progress.positions) || !valid(progress.processed)) return;
  const total = BigInt(progress.positions), processed = BigInt(progress.processed);
  if (!total || processed > total) return;
  return {total,processed,remaining:total-processed};
}

/** Comparison only. Never feed an unresolved tie to recommendedAuctionGearResult. */
export function marketComparisonRows(assembly: AuctionGearAssemblyResult, stale: boolean) {
  const stage = assembly.enhancementOptimization;
  const rows = stage?.comparablePurchases;
  if (stale || !assembly.marketFinalized || !assembly.discoveryComplete || !stage ||
      stage.recommendations.length || !stage.reasons.includes("purchase_unresolved") ||
      stage.reasons.includes("purchase_quote_changed") || stage.reasons.includes("equipped_unresolved") ||
      !rows || rows.length < 2 || rows.length > 5) return [];
  const verified = rows.every(({configuration:c,simulation,comparison}) =>
    c.status === "priced" && c.totalCopper !== null && Number.isSafeInteger(c.totalCopper) &&
    c.totalCopper >= c.itemsCopper && c.totalCopper <= assembly.budgetCopper &&
    simulation.iterations === 2000 && simulation.engine === rows[0].simulation.engine &&
    comparison.baselineDps === rows[0].comparison.baselineDps && comparison.candidateDps === simulation.dps &&
    comparison.deltaDps > 0 && comparison.uncertainty.significant);
  return verified ? rows : [];
}
