import { confirmedTrinketSwap } from "./auctionTrinketPurchase";
import { marketRingIdentity } from "./auctionGearRingMirrors";
import { gearNumbers, numericField } from "./auctionGearCore";
import type { AuctionGearContext } from "./auctionGearRunner";
import type { AuctionGearOption, GearPlanSimulation } from "./auctionGearTypes";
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
  const alternatives = saved.stage.comparablePurchases;
  let rows = (alternatives ?? saved.stage.recommendations).filter(row => {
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
  if (alternatives) {
    // Removing a missing receipt must never turn a tie into a certified win.
    if (rows.length !== alternatives.length || rows.length < 2) return;
    rows.sort((a,b)=>a.configuration.totalCopper! - b.configuration.totalCopper! ||
      a.configuration.key.localeCompare(b.configuration.key));
    return {...saved,validUntil,stage:{...saved.stage,recommendations:[],comparablePurchases:rows}};
  }
  return {...saved, validUntil, stage:{...saved.stage,recommendations:winners(rows,context.input.objective ?? "dps")}};
}

// Validate the finalists and their cheaper controls against the same precise baseline
// used by the background traversal. Commit only a complete, comparable set.
export async function refineEnhancementLeaders(saved: AuctionEnhancementLeaders, context: AuctionGearContext,
  options: AuctionGearOption[], signal: AbortSignal, adaptive = false): Promise<AuctionEnhancementLeaders | undefined> {
  const objective = context.input.objective ?? "dps";
  const check = () => {
    signal.throwIfAborted();
    if (adaptive) {
      if (saved.market !== context.market.id || saved.profile !== context.profileFingerprint)
        throw new Error("search_expired");
      assertFreshMarket(context.market);
    }
  };
  check();
  const first = await measureLeaders(saved, context, options, signal, "finalist", check);
  check();
  if (!adaptive || objective !== "dps") {
    const recommendations = winners(first.rows, objective);
    return recommendations.length ? {...saved,stage:{...saved.stage,recommendations}} : undefined;
  }
  // All preview alternatives have now had 750 iterations. Limit the second
  // pass to the five highest DPS estimates and the original equipment.
  const ranked = (rows: Row[]) => rows.slice().sort((a,b) => b.simulation.dps - a.simulation.dps ||
    a.configuration.totalCopper! - b.configuration.totalCopper! || a.configuration.key.localeCompare(b.configuration.key));
  // Stripping upgrades for cheaper controls can reintroduce mirrors after
  // screening. Prove equivalence again on the actual 750-iteration receipts.
  const identity = marketRingIdentity(context,first.byId,first.baseline.engine);
  const seen = new Set<string>();
  const top: Row[] = [];
  for (const row of ranked(first.rows)) {
    const key = identity?.(row);
    if (key) {
      const {dps,dpsError} = row.simulation;
      const measured = JSON.stringify([key,dps,dpsError]);
      if (seen.has(measured)) continue;
      seen.add(measured);
    }
    top.push(row);
    if (top.length === 5) break;
  }
  if (!top.length) return;
  const contenders = (rows: Row[], baseline: GearPlanSimulation) => {
    const best = rows[0].simulation.dps > baseline.dps ? rows[0].simulation : baseline;
    // Two looks at up to six builds. 3.6 exceeds the two-sided normal
    // Bonferroni cutoff for 30 comparisons with a 1% family error target.
    const close = (score: GearPlanSimulation) =>
      best.dps - score.dps <= 3.6 * Math.hypot(best.dpsError, score.dpsError);
    return { rows: rows.filter(row => close(row.simulation)), equipped: close(baseline) };
  };
  let remaining = contenders(top,first.baseline);
  let control = first.baseline;
  if (remaining.rows.length && (remaining.equipped || remaining.rows.length > 1)) {
    const confirmation = await measureLeaders({...saved,stage:{...saved.stage,recommendations:remaining.rows}},
      context, options, signal, "confirm", check);
    check();
    if (confirmation.rows.length !== remaining.rows.length) throw new Error("invalid_simulation_result");
    control = confirmation.baseline;
    remaining = contenders(ranked(confirmation.rows),control);
    if (!remaining.equipped && confirmedTrinketSwap(remaining.rows,confirmation.rows,control)) {
      return {...saved,validUntil:0,stage:{...saved.stage,recommendations:[remaining.rows[0]],
        comparablePurchases:undefined,reasons:[...(saved.stage.reasons ?? []),"trinket_order_unresolved"]}};
    }
  }
  if (!remaining.rows.length) return;
  if (remaining.equipped || remaining.rows.length !== 1) {
    const reason = remaining.equipped ? "equipped_unresolved" : "purchase_unresolved";
    // A close runner-up can still overlap the equipped baseline. Test each
    // displayed gain with the same simultaneous threshold as the decision.
    const improved = remaining.equipped ? [] : remaining.rows.filter(row=>
      row.simulation.iterations === 2000 && row.comparison.uncertainty.significant &&
      row.simulation.dps-control.dps > 3.6*Math.hypot(row.simulation.dpsError,control.dpsError));
    return {...saved, validUntil:0, stage:{...saved.stage, recommendations:[],
      comparablePurchases:improved.length>=2 ? improved : undefined,
      reasons:[...(saved.stage.reasons ?? []), reason]}};
  }
  const recommendations = winners(remaining.rows,objective);
  return recommendations.length ? {...saved,stage:{...saved.stage,recommendations}} : undefined;
}

async function measureLeaders(saved: AuctionEnhancementLeaders, context: AuctionGearContext,
  options: AuctionGearOption[], signal: AbortSignal, mode: "finalist" | "confirm", check: () => void) {
  const byId = new Map(options.map(o => [o.id, o]));
  const iterations = mode === "confirm" ? 2000 : 750;
  const baseline = await context.simulate([],signal,undefined,mode);
  check();
  if (baseline.iterations !== iterations) throw new Error("invalid_simulation_result");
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
      // Removing every paid edit to an owned item yields exactly the
      // baseline already measured above. It cannot be a purchase finalist.
      if (control !== full && !selected.length && !control.ownedChanges?.length &&
          !control.consumables.length && control.itemsCopper === 0) continue;
      if (seen.has(control.key)) continue;
      const consumables = full.consumables.filter(item => control.consumables.some(c =>
        c.itemId === item.itemId && c.quantity === item.quantity && c.kind === item.kind));
      if (consumables.length !== control.consumables.length || consumables.some(c => c.quotedCopper === null)) continue;
      const total = control === full ? full.totalCopper : renewedPrice(full.itemsCopper,context.input.budgetCopper,consumables);
      if (total === null || total < 0) continue;
      const configuration = control === full ? full : {...control, consumables, sourceUpdatedAt:full.sourceUpdatedAt,totalCopper:total};
      // A stale preview cannot suppress a later independently priced receipt.
      seen.add(control.key);
      jobs.push(async jobSignal => {
        check();
        const measured = await context.simulate(customizedAuctionGearOptions(selected,configuration),jobSignal,
          ownedAuctionGearChanges(configuration),mode);
        check();
        if (baseline.engine !== measured.engine || row.simulation.engine !== measured.engine ||
            measured.iterations !== iterations) throw new Error("invalid_simulation_result");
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
  return {baseline, rows:precise, byId};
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
