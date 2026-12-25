import { trinketFinalistIdentity } from "./auctionTrinketPurchase";
import { marketRingIdentity } from "./auctionGearRingMirrors";
import { commodityQuoteCoverage } from "./auctionGearCost";
import { openMarketPage, type MarketContinuation } from "./auctionGearMarketCheckpoint";
import { marketSeeds, newMarketCursor } from "./auctionGearMarketSeeds";
import { assertFreshMarket } from "./auctionMarket";
import type { AuctionGearContext } from "./auctionGearRunner";
import type { AuctionGearOption, GearPlanSimulation } from "./auctionGearTypes";
import { gearNumbers } from "./auctionGearCore";
import { encodeEquipment } from "./gearCompatibility";
import { candidateLoadoutItem } from "./gearSimulation";
import { evaluateAuctionEnhancementStage, type AuctionEnhancementStageResult, type AuctionEnhancementStageState } from "./auctionGearEnhancementStage";
import { refineEnhancementLeaders, refreshEnhancementLeaders } from "./auctionEnhancementLeaders";

// Only generate additional seeds. All eligible slots remain in the planner's
// original pool. A level increase alone is never a recommendation.
function armorProposals(context: AuctionGearContext, options: AuctionGearOption[], op: 81 | 91) {
  const ordered = options.slice().sort((a,b)=>a.id.localeCompare(b.id));
  const {selectedSlots,budgetCopper} = context.input;
  const items = context.loadout.concat(ordered.map(o=>candidateLoadoutItem(o.candidate)));
  const facts = new Float64Array(8*items.length + 3*ordered.length);
  facts.set(encodeEquipment(items,selectedSlots));
  let p = 8*items.length;
  for (const {candidate,variantKey,costCopper} of ordered) {
    facts[p++] = costCopper;
    facts[p++] = candidate.variants.find(v=>v.key === variantKey)?.itemLevel ?? 0;
    facts[p++] = context.currentBySlot.get(candidate.slotType)?.itemLevel ?? NaN;
  }
  const picked = gearNumbers(op,facts,[context.specId,context.loadout.length,budgetCopper,
    Number(!!selectedSlots && !selectedSlots.includes("OFF_HAND"))],20);
  const proposals: AuctionGearOption[][] = [];
  for (let i=0; i<picked.length;) {
    const length=picked[i++];
    proposals.push(Array.from(picked.subarray(i,i+length),j=>ordered[j]));
    i+=length;
  }
  return proposals;
}

export function marketArmorSeeds(context: AuctionGearContext, options: AuctionGearOption[]) {
  return armorProposals(context,options,81);
}

export function marketTierSeeds(context: AuctionGearContext, options: AuctionGearOption[]) {
  const tier=options.filter(o=>o.candidate.eligible && o.candidate.constraints?.setId && !o.customization);
  return tier.length ? armorProposals(context,tier,91) : [];
}

type MarketRow = AuctionEnhancementStageResult["recommendations"][number];

// Keep the strongest distinct receipts even when several share a gear seed.
// The unchanged baseline gets its own independent measurement during refinement.
export function marketDpsShortlist(identity?: (row: MarketRow) => string | undefined) {
  const identities = new WeakMap<MarketRow,string>();
  function key(row: MarketRow) {
    if (!identity) return row.configuration.key;
    let value = identities.get(row);
    if (!value) {
      const purchase = identity(row);
      value = purchase ? "purchase:" + purchase : "config:" + row.configuration.key;
      identities.set(row,value);
    }
    return value;
  }
  const best: MarketRow[] = [];
  const compare = (a: MarketRow, b: MarketRow) => b.simulation.dps - a.simulation.dps ||
    a.configuration.totalCopper! - b.configuration.totalCopper! ||
    a.configuration.key.localeCompare(b.configuration.key);
  function offer(config: MarketRow["configuration"], describe: () => MarketRow, simulation: GearPlanSimulation) {
    if (config.status !== "priced" || config.totalCopper === null || !Number.isFinite(simulation.dps) ||
        (!config.itemsCopper && !config.ownedChanges?.length)) return;
    const index = best.findIndex(row => row.configuration.key === config.key);
    if (index >= 0) {
      if (best[index].configuration.totalCopper! <= config.totalCopper) return;
      best.splice(index, 1);
    }
    if (best.length === 5 && simulation.dps < best[4].simulation.dps) return;
    const candidate = describe();
    if (identity) {
      const id = key(candidate);
      const mirror = best.findIndex(row => key(row) === id);
      if (mirror >= 0) {
        if (compare(best[mirror],candidate) <= 0) return;
        best.splice(mirror,1);
      }
    }
    best.push(candidate);
    best.sort(compare);
    if (best.length > 5) best.pop();
  }
  return {offer, best, key};
}

export async function screenMarket(context: AuctionGearContext, options: AuctionGearOption[],
  baseline: GearPlanSimulation, leaders: string[][], signal: AbortSignal,
  quote?: Parameters<typeof evaluateAuctionEnhancementStage>[0]["quote"], continuation?: MarketContinuation) {
  if (!context.coverage.discoveryComplete) throw new Error("search_not_ready");
  const market = context.market.id, profile = context.profileFingerprint;
  const byId = new Map(options.map(o => [o.id,o]));
  const unique = new Map<string,AuctionGearOption[]>();
  const seeds = [...marketTierSeeds(context,options),...marketArmorSeeds(context,options)];
  for (const ids of [...leaders,...seeds.map(set => set.map(o=>o.id)),[]]) {
    const selected = ids.map(id=>byId.get(id));
    if (!selected.every((o): o is AuctionGearOption => !!o)) continue;
    unique.set(JSON.stringify(ids.slice().sort()), selected);
  }
  const rows: AuctionEnhancementStageResult["recommendations"] = [];
  const ring = marketRingIdentity(context,byId,baseline.engine);
  const trinket = context.input.combatPolicy ? undefined : trinketFinalistIdentity(byId,baseline.engine);
  const shortlist = context.input.objective === "value" ? undefined :
    marketDpsShortlist(trinket ? row => trinket(row) ?? ring?.(row) : ring);
  const session = continuation && shortlist
    ? await openMarketPage(context,options,baseline,signal,continuation,quote) : undefined;
  const pass = session ? session.page.expanding ? "expand" : "sample" : "single";
  const reasons = new Set<string>(session?.page.reasons);
  reasons.delete("market_enhancements_pending");
  reasons.delete("market_preview_timeout");
  for (const row of session?.page.best ?? []) shortlist?.offer(row.configuration,()=>row,row.simulation);
  const state: AuctionEnhancementStageState = session?.initial ?? {checkpoints:{}};
  const lanes = [state];
  async function preview(selected: AuctionGearOption[], deadline: number,
    localState = state, jobSignal = signal) {
    signal.throwIfAborted();
    const stage = await evaluateAuctionEnhancementStage({
      marketPass:pass,onLargeMarket:()=>{ if (session) session.page.needsExpansion = true; },
      preview:true,onMeasured:shortlist?.offer,includeObjectiveAlternatives:true,finalists:[{label:"leader",options:selected}],
      weightContext:{spec:context.specSlug,equipped:context.currentBySlot},
      nativePlayerLevel:context.character.level,selectedSlots:context.input.selectedSlots,
      equipment:context.armory.equipment,loadout:context.loadout,specId:context.specId,level:context.character.level,
      professions:context.armory.professions,faction:context.character.faction?.type,region:context.character.region,
      engine:baseline.engine,profileFingerprint:context.profileFingerprint,
      encounter:{scenario:context.input.scenario,...context.encounter},budgetCopper:context.input.budgetCopper,
      objective:context.input.objective ?? "dps",baseline,
      simulate:(picks,sig,owned)=>!picks.length && !owned?.length
        ? Promise.resolve(baseline) : context.simulate(picks,sig,owned),
      state:localState,quote:session?.quote ?? quote,signal:jobSignal,
      shouldYield:()=>Date.now() >= deadline || !!continuation?.shouldYield?.(),
    });
    for (const reason of stage.reasons) reasons.add(reason);
    if (!stage.complete) reasons.add("market_preview_timeout");
    return stage;
  }
  let stage: AuctionEnhancementStageResult | undefined;
  // Spend unused time from the unchanged equipment preview on additional
  // purchases. Preserve the same combined deadline for these two steps.
  const completed = new Set<string>();
  // Only keep the current primary seeds. Replaying a completed stage is
  // safe after the same price and input checks as the supplemental cursor.
  const primaryStages = session?.page.primary;
  if (primaryStages) for (const key of Object.keys(primaryStages)) {
    if (!unique.has(key)) delete primaryStages[key];
  }
  // Primary selections (including no new gear) can time out while trying
  // upgrades. Their ids never overlap the numeric supplemental positions.
  const partial = session?.page.partial;
  if (partial) for (const key of Object.keys(partial)) {
    if (key.startsWith("[") && !unique.has(key)) delete partial[key];
  }
  let pendingEnhancements = 0;
  let spare = 0;
  for (const [key,selected] of unique) {
    const until = Date.now()+9000;
    signal.throwIfAborted();
    state.checkpoints = partial?.[key] ?? {};
    stage = primaryStages?.[key] ?? await preview(selected,until);
    if (partial) {
      if (stage.complete) delete partial[key];
      else {
        partial[key] = state.checkpoints;
        pendingEnhancements++;
      }
    }
    rows.push(...stage.recommendations.filter(r => r.configuration.status === "priced").slice(0,2));
    if (stage.complete) {
      completed.add(key);
      if (primaryStages) primaryStages[key] = stage;
    }
    if (!selected.length) spare = Math.max(0,until-Date.now());
  }
  if (!stage) throw new Error("search_not_ready");
  if (shortlist) {
    const deadline = Date.now()+9000+spare;
    const cancel = new AbortController();
    const jobSignal = AbortSignal.any([signal,cancel.signal]);
    const cursor = session?.page.cursor ?? newMarketCursor();
    const seeds = marketSeeds(context,options,jobSignal,
      ()=>Date.now()>=deadline || !!continuation?.shouldYield?.(),cursor);
    let evaluated = session?.page.evaluated ?? 0;
    // Async generators serialize next(). Only independent simulations run
    // concurrently. Checkpoints and quote updates are local to each lane.
    async function lane(local: AuctionEnhancementStageState) {
      for (;;) {
        const next = await seeds.next();
        if (next.done === true) {
          if (next.value === "yielded") reasons.add("market_preview_timeout");
          return;
        }
        const {options:selected,position,commit} = next.value;
        const key = JSON.stringify(selected.map(o=>o.id).sort());
        // A primary that timed out has its own resumable checkpoint. Leave
        // the cursor position pending until that gear has actually finished.
        if (partial?.[key]) return;
        if (!completed.has(key)) {
          local.checkpoints = session?.page.partial[position] ?? {};
          const result = await preview(selected,deadline,local,jobSignal);
          if (!result.complete) {
            if (session) session.page.partial[position] = local.checkpoints;
            return;
          }
        }
        commit();
        evaluated++;
        if (session) {
          delete session.page.partial[position];
          session.page.evaluated = evaluated;
          session.save(shortlist!.best,reasons);
        }
      }
    }
    const capacity = options.length > 1 ? await context.simulate.concurrency?.(signal) : 1;
    const second = {checkpoints:{},quotedItemIds:state.quotedItemIds,quotes:state.quotes};
    if (capacity === 2) lanes.push(second);
    const jobs = capacity === 2 ? [lane(state),lane(second)] : [lane(state)];
    try { await Promise.all(jobs); }
    catch (error) {
      cancel.abort();
      await Promise.allSettled(jobs);
      throw error;
    } finally {
      if (session?.page.needsExpansion) reasons.add("market_enhancements_pending");
      session?.save(shortlist.best,reasons,true);
    }
    const more = session?.page.needsExpansion;
    if (session && more && !pendingEnhancements && !cursor.pending.length && cursor.next === cursor.count) {
      // Only transition after every equipment assignment had its first
      // opportunity. The same snapshot, prices and five best receipts survive.
      session.page.sampleLeaders = shortlist.best.slice();
      session.page.expanding = true;
      delete session.page.needsExpansion;
      session.page.primary = {};
      session.page.partial = {};
      session.page.cursor = newMarketCursor();
      session.page.evaluated = 0;
      session.save(shortlist.best,reasons,true);
    }
    if (cursor.count) {
      stage = {...stage,marketProgress:{positions:String(BigInt(cursor.count)-1n),
        processed:String(BigInt(cursor.next)-1n-BigInt(cursor.pending.length)),evaluated,
        pending:cursor.pending.length,...(pass==="expand"?{expanding:true}:{}),
        ...(pendingEnhancements || more ? {pendingEnhancements:pendingEnhancements || 1} : {})}};
    }
    const retained = new Map<string, MarketRow>();
    // Keep at most five prior challengers within two combined standard
    // errors. This only schedules checks, never declares scores equivalent.
    // The global top five stay first and always go to independent refinement.
    const leader = shortlist.best[0]?.simulation;
    const challengers = leader && pass === "expand" ? session?.page.sampleLeaders?.filter(({simulation})=>
      simulation.engine === leader.engine && simulation.iterations === leader.iterations &&
      leader.dps - simulation.dps <= 2 * Math.hypot(leader.dpsError,simulation.dpsError)) : undefined;
    for (const row of [...shortlist.best, ...rows, ...(challengers ?? [])]) {
      if (!row.optionIds.length && !row.configuration.ownedChanges?.length) continue;
      try { assertFreshMarket({sourceUpdatedAt:row.configuration.sourceUpdatedAt ?? ""}); }
      catch { reasons.add("market_unverified"); continue; }
      const id = shortlist.key(row);
      const existing = retained.get(id);
      if (!existing || row.configuration.totalCopper! < existing.configuration.totalCopper!)
        retained.set(id, row);
    }
    rows.splice(0,rows.length,...retained.values());
  }
  const candidates = {market,profile,validUntil:0,
    stage:{...stage,commodityCoverage:commodityQuoteCoverage(...lanes),recommendations:rows}};
  return {candidates, reasons};
}

export async function finalizeMarket(context: AuctionGearContext, options: AuctionGearOption[],
  baseline: GearPlanSimulation, leaders: string[][], signal: AbortSignal,
  continuation?: MarketContinuation): Promise<AuctionEnhancementStageResult> {
  const screened = await screenMarket(context,options,baseline,leaders,signal,undefined,continuation);
  return verifyMarketCandidates(context,options,screened,signal);
}

export async function verifyMarketCandidates(context: AuctionGearContext, options: AuctionGearOption[],
  screened: Awaited<ReturnType<typeof screenMarket>>, signal: AbortSignal,
  quote?: Parameters<typeof refreshEnhancementLeaders>[4]): Promise<AuctionEnhancementStageResult> {
  const {candidates} = screened;
  const reasons = new Set(screened.reasons);
  const {stage} = candidates;
  const precise = stage.recommendations.length ? await refineEnhancementLeaders(candidates,context,options,signal,true) : undefined;
  for (const reason of precise?.stage.reasons ?? []) reasons.add(reason);
  const refresh = precise && (precise.stage.recommendations.length || precise.stage.comparablePurchases?.length);
  const fresh = precise && refresh ? await refreshEnhancementLeaders(precise,context,options,signal,quote) : undefined;
  signal.throwIfAborted();
  if (candidates.market !== context.market.id || candidates.profile !== context.profileFingerprint)
    throw new Error("search_expired");
  assertFreshMarket(context.market);
  const recommendations = fresh?.stage.recommendations ?? [];
  const comparablePurchases = fresh?.stage.comparablePurchases;
  if (refresh && !recommendations.length && !comparablePurchases?.length) reasons.add("purchase_quote_changed");
  for (const row of recommendations) {
    row.purchases = row.purchases.map(p=>({...p,currentItem:context.currentBySlot.get(p.slotType)}));
  }
  return {...stage,complete:false,searchLimited:true,traversal:undefined,reasons:[...reasons],
    status:recommendations.length ? "ready" : "unavailable",recommendations,comparablePurchases};
}
