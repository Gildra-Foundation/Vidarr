import { assertFreshMarket } from "./auctionMarket";
import type { AuctionGearContext } from "./auctionGearRunner";
import type { AuctionGearOption, GearPlanSimulation } from "./auctionGearTypes";
import { gearNumbers } from "./auctionGearCore";
import { encodeEquipment } from "./gearCompatibility";
import { candidateLoadoutItem } from "./gearSimulation";
import { evaluateAuctionEnhancementStage, type AuctionEnhancementStageResult } from "./auctionGearEnhancementStage";
import { refineEnhancementLeaders, refreshEnhancementLeaders } from "./auctionEnhancementLeaders";

// Only generate additional seeds. All eligible slots remain in the planner's
// original pool. A level increase alone is never a recommendation.
export function marketArmorSeeds(context: AuctionGearContext, options: AuctionGearOption[]) {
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
  const picked = gearNumbers(81,facts,[context.specId,context.loadout.length,budgetCopper,
    Number(!!selectedSlots && !selectedSlots.includes("OFF_HAND"))],20);
  const mid = 1+picked[0];
  return [picked.subarray(1,mid),picked.subarray(mid+1)].map(set=>Array.from(set,i=>ordered[i]));
}

export async function finalizeMarket(context: AuctionGearContext, options: AuctionGearOption[],
  baseline: GearPlanSimulation, leaders: string[][], signal: AbortSignal): Promise<AuctionEnhancementStageResult> {
  if (!context.coverage.discoveryComplete) throw new Error("search_not_ready");
  const market = context.market.id, profile = context.profileFingerprint;
  const byId = new Map(options.map(o => [o.id,o]));
  const unique = new Map<string,AuctionGearOption[]>();
  for (const ids of [...leaders,...marketArmorSeeds(context,options).map(set => set.map(o=>o.id)),[]]) {
    const selected = ids.map(id=>byId.get(id));
    if (!selected.every((o): o is AuctionGearOption => !!o)) continue;
    unique.set(JSON.stringify(ids.slice().sort()), selected);
  }
  const rows: AuctionEnhancementStageResult["recommendations"] = [];
  const reasons = new Set<string>();
  let stage: AuctionEnhancementStageResult | undefined;
  for (const selected of unique.values()) {
    signal.throwIfAborted();
    const deadline = Date.now() + 9000;
    stage = await evaluateAuctionEnhancementStage({
      preview:true,includeObjectiveAlternatives:true,finalists:[{label:"leader",options:selected}],
      weightContext:{spec:context.specSlug,equipped:context.currentBySlot},
      nativePlayerLevel:context.character.level,selectedSlots:context.input.selectedSlots,
      equipment:context.armory.equipment,loadout:context.loadout,specId:context.specId,level:context.character.level,
      professions:context.armory.professions,faction:context.character.faction?.type,region:context.character.region,
      engine:baseline.engine,profileFingerprint:context.profileFingerprint,
      encounter:{scenario:context.input.scenario,...context.encounter},budgetCopper:context.input.budgetCopper,
      objective:context.input.objective ?? "dps",baseline,simulate:context.simulate,
      state:{checkpoints:{}},signal,shouldYield:()=>Date.now() >= deadline,
    });
    for (const reason of stage.reasons) reasons.add(reason);
    rows.push(...stage.recommendations.filter(r => r.configuration.status === "priced").slice(0,2));
  }
  if (!stage) throw new Error("search_not_ready");
  const candidates = {market,profile,validUntil:0,
    stage:{...stage,recommendations:rows}};
  const precise = rows.length ? await refineEnhancementLeaders(candidates,context,options,signal,true) : undefined;
  for (const reason of precise?.stage.reasons ?? []) reasons.add(reason);
  const fresh = precise?.stage.recommendations.length ? await refreshEnhancementLeaders(precise,context,options,signal) : undefined;
  signal.throwIfAborted();
  if (candidates.market !== context.market.id || candidates.profile !== context.profileFingerprint)
    throw new Error("search_expired");
  assertFreshMarket(context.market);
  const recommendations = fresh?.stage.recommendations ?? [];
  if (precise?.stage.recommendations.length && !recommendations.length) reasons.add("purchase_quote_changed");
  for (const row of recommendations) {
    row.purchases = row.purchases.map(p=>({...p,currentItem:context.currentBySlot.get(p.slotType)}));
  }
  return {...stage,complete:false,searchLimited:true,traversal:undefined,reasons:[...reasons],
    status:recommendations.length ? "ready" : "unavailable",recommendations};
}
