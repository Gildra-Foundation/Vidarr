import { gearNumbers, numericField } from "./auctionGearCore";
import type { AuctionGearContext } from "./auctionGearRunner";
import type { AuctionGearOption } from "./auctionGearTypes";
import { auctionEnhancementScenarioFinalists, type AuctionEnhancementStageResult as Stage,
  type AuctionEnhancedRecommendation as Row } from "./auctionGearEnhancementStage";
import { auctionPlanCost } from "./auctionGearPlanner";
import { exactCommodityPrices } from "./auctionBrowserData";
import { exactCommodityQuote } from "./auctionGearCost";
import { assertFreshMarket, MARKET_MAX_AGE_MS } from "./auctionMarket";
import { customizedAuctionGearOptions, ownedAuctionGearChanges } from "./auctionGearEnhancedConfiguration";
import { compareGearSimulationResults } from "./gearSimulation";

// Per-search only. These are display candidates, never a proof of traversal,
// a cross-character cache or a substitute for final certification.
export type AuctionEnhancementLeaders = {
  market: string; profile: string; validUntil: number; stage: Stage;
};

function renewedPrice(items: number, budget: number, consumables: Row["configuration"]["consumables"]) {
  const amounts = Float64Array.from(consumables,c=>numericField(c.quotedCopper ?? NaN));
  return gearNumbers(82,amounts,[numericField(items),numericField(budget)],1)[0];
}

type Objective = "dps" | "value";
function winners(rows: Row[], objective: Objective) {
  return auctionEnhancementScenarioFinalists(rows.filter(row =>
    row.configuration.status === "priced" && row.configuration.totalCopper !== null &&
    row.comparison.deltaDps > 0 && row.comparison.uncertainty.significant), objective);
}

export function retainEnhancementLeaders(saved: AuctionEnhancementLeaders | undefined,
  stage: Stage, context: AuctionGearContext, validUntil: number): AuctionEnhancementLeaders | undefined {
  if (saved && (saved.market !== context.market.id || saved.profile !== context.profileFingerprint)) saved = undefined;
  const control = saved?.stage.recommendations[0];
  const incoming = stage.recommendations.filter(row => !control || comparableTo(row, control));
  const rows = winners([...(saved?.stage.recommendations ?? []), ...incoming], context.input.objective ?? "dps");
  if (!rows.length) return;
  return { market: context.market.id, profile: context.profileFingerprint,
    validUntil: Math.min(saved?.validUntil ?? validUntil, validUntil),
    stage: { ...stage, complete: false, searchLimited: true, traversal: "preview", recommendations: rows } };
}

export async function refreshEnhancementLeaders(saved: AuctionEnhancementLeaders, context: AuctionGearContext,
  options: AuctionGearOption[], signal: AbortSignal, quote = exactCommodityPrices): Promise<AuctionEnhancementLeaders | undefined> {
  signal.throwIfAborted();
  if (saved.market !== context.market.id || saved.profile !== context.profileFingerprint) return;
  const byId = new Map(options.map(o => [o.id, o]));
  let rows = saved.stage.recommendations.filter(row => {
    const selected = row.optionIds.map(id => byId.get(id));
    return selected.every((o): o is AuctionGearOption => Boolean(o)) &&
      row.purchases.length === selected.length && selected.every((option, index) => {
        const purchase = row.purchases[index];
        return purchase.auctionId === option.auctionId && purchase.itemId === option.candidate.itemId &&
          purchase.variantKey === option.variantKey && purchase.slotType === option.candidate.slotType &&
          purchase.quantity === option.quantity && purchase.lotCostCopper === option.costCopper;
      }) && auctionPlanCost(selected) === row.configuration.itemsCopper;
  });
  if (!rows.length) return;
  let validUntil = saved.validUntil;
  // Renew before the next assembly slice can cross the receipt deadline.
  if (Date.now() + 12_000 >= validUntil) {
    const ids = rows.flatMap(row => row.configuration.consumables.map(item => item.itemId));
    const fresh = await quote(context.character.region, [...new Set(ids)], {refresh:true,signal});
    signal.throwIfAborted();
    assertFreshMarket({ sourceUpdatedAt: fresh.sourceUpdatedAt ?? "" });
    validUntil = Math.min(Date.parse(fresh.fetchedAt) + 60_000, Date.parse(fresh.sourceUpdatedAt ?? "") + MARKET_MAX_AGE_MS);
    if (!Number.isFinite(validUntil) || validUntil <= Date.now()) return;
    rows = rows.flatMap(row => {
      const configuration = structuredClone(row.configuration);
      for (const item of configuration.consumables) {
        const receipt = exactCommodityQuote(fresh.prices[item.itemId]?.ladder ?? [], item.quantity);
        if (receipt.totalCopper === null || receipt.missingQuantity) return [];
        item.quotedCopper = receipt.totalCopper;
        item.levels = receipt.levels;
      }
      const total = renewedPrice(configuration.itemsCopper,context.input.budgetCopper,configuration.consumables);
      if (total < 0) return [];
      configuration.totalCopper = total;
      configuration.sourceUpdatedAt = fresh.sourceUpdatedAt;
      return [{...row,configuration}];
    });
  }
  if (!rows.length) return;
  return {...saved, validUntil, stage:{...saved.stage,recommendations:winners(rows,context.input.objective ?? "dps")}};
}

// Validate the finalists and their cheaper controls against the same precise baseline
// used by the background traversal. Commit only a complete, comparable set.
export async function refineEnhancementLeaders(saved: AuctionEnhancementLeaders, context: AuctionGearContext,
  options: AuctionGearOption[], signal: AbortSignal) {
  const byId = new Map(options.map(o => [o.id, o]));
  const baseline = await context.simulate([],signal,undefined,"finalist");
  const jobs: ((signal: AbortSignal) => Promise<Row>)[] = [];
  const seen = new Set<string>();
  for (const row of saved.stage.recommendations) {
    signal.throwIfAborted();
    const selected = row.optionIds.map(id => byId.get(id));
    if (!selected.every((o): o is AuctionGearOption => Boolean(o))) continue;
    const { previewAlternatives = [], ...full } = row.configuration;
    // Price refreshes can occur between screening and confirmation. Each
    // control retains a whole category, so its exact quantities must match.
    for (const control of [full, ...previewAlternatives]) {
      signal.throwIfAborted();
      if (seen.has(control.key)) continue;
      seen.add(control.key);
      const consumables = full.consumables.filter(item => control.consumables.some(c =>
        c.itemId === item.itemId && c.quantity === item.quantity && c.kind === item.kind));
      if (consumables.length !== control.consumables.length || consumables.some(c => c.quotedCopper === null)) continue;
      const total = control === full ? full.totalCopper : renewedPrice(full.itemsCopper,context.input.budgetCopper,consumables);
      if (total === null || total < 0) continue;
      const configuration = control === full ? full : {...control, consumables, sourceUpdatedAt:full.sourceUpdatedAt,totalCopper:total};
      jobs.push(async jobSignal => {
        const measured = await context.simulate(customizedAuctionGearOptions(selected,configuration),jobSignal,
          ownedAuctionGearChanges(configuration),"finalist");
        if (baseline.engine !== measured.engine || row.simulation.engine !== measured.engine ||
            baseline.iterations !== 750 || measured.iterations !== 750) throw new Error("invalid_simulation_result");
        return {...row,configuration,simulation:measured,comparison:compareGearSimulationResults(baseline,measured)};
      });
    }
  }
  // Respect the native worker's capacity. Index by submission order so that
  // completion timing never breaks ties. A failed lane cancels its sibling.
  const capacity = jobs.length > 1 ? await context.simulate.concurrency?.(signal) : 1;
  const cancel = new AbortController();
  const jobSignal = AbortSignal.any([signal,cancel.signal]);
  const precise: Row[] = [];
  let next = 0;
  const lane = async () => {
    while (next < jobs.length) {
      jobSignal.throwIfAborted();
      const index = next++;
      precise[index] = await jobs[index](jobSignal);
    }
  };
  const lanes = capacity === 2 ? [lane(),lane()] : [lane()];
  try { await Promise.all(lanes); }
  catch (error) {
    cancel.abort(error);
    await Promise.allSettled(lanes);
    throw error;
  }
  signal.throwIfAborted();
  const recommendations = winners(precise,context.input.objective ?? "dps");
  return recommendations.length ? {...saved,stage:{...saved.stage,recommendations}} : undefined;
}

function comparableTo(row: Row, control: Row) {
  return row.simulation.engine === control.simulation.engine && row.simulation.iterations === control.simulation.iterations &&
    row.comparison.baselineDps === control.comparison.baselineDps;
}

export function visibleEnhancementLeaders(result: Stage, saved: AuctionEnhancementLeaders, objective: Objective) {
  if (result.complete || Date.now() >= saved.validUntil) return result;
  const previous = saved.stage.recommendations;
  if (!previous.length) return result;
  const control = previous[0];
  const comparable = result.recommendations.filter(row => comparableTo(row, control));
  const recommendations = winners([...previous, ...comparable],objective);
  if (!recommendations.length || !recommendations.some(r => previous.includes(r))) return result;
  return {...result,recommendations, searchLimited:true, verifiedObjectives:undefined, verifiedValueKey:undefined, finalistRecheck:undefined};
}
