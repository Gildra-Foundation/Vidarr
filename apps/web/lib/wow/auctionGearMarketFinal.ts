import type { AuctionGearContext } from "./auctionGearRunner";
import type { AuctionGearOption, GearPlanSimulation } from "./auctionGearTypes";
import { auctionPlanLoadout } from "./auctionGearPlanner";
import { evaluateAuctionEnhancementStage, type AuctionEnhancementStageResult } from "./auctionGearEnhancementStage";
import { refineEnhancementLeaders, refreshEnhancementLeaders } from "./auctionEnhancementLeaders";

// Only generate additional seeds. All eligible slots remain in the planner's
// original pool. A level increase alone is never a recommendation.
export function marketArmorSeeds(context: AuctionGearContext, options: AuctionGearOption[]) {
  const armor = new Set(["HEAD","SHOULDER","BACK","CHEST","WRIST","HANDS","WAIST","LEGS","FEET"]);
  const pool = options.flatMap(option => {
    const slot = option.candidate.slotType;
    const level = context.currentBySlot.get(slot)?.itemLevel;
    if (!armor.has(slot) || level === undefined) return [];
    const variant = option.candidate.variants.find(v => v.key === option.variantKey);
    const gain = (variant?.itemLevel ?? 0) - level;
    return gain > 0 && option.costCopper > 0 ? [{option, gain, slot}] : [];
  });
  return [false,true].map(economy => {
    const score = (row: typeof pool[number]) => economy ? row.gain / Math.sqrt(row.option.costCopper) : row.gain;
    const chosen: AuctionGearOption[] = [];
    const used = new Set<string>();
    let remaining = context.input.budgetCopper;
    for (const {option,slot} of pool.sort((a,b) => score(b)-score(a) ||
      a.option.costCopper-b.option.costCopper || a.option.id.localeCompare(b.option.id))) {
      if (used.has(slot) || option.costCopper > remaining) continue;
      try { auctionPlanLoadout(context.loadout,[...chosen,option],context.specId,context.input.selectedSlots); }
      catch { continue; }
      chosen.push(option);
      used.add(slot);
      remaining -= option.costCopper;
    }
    return chosen;
  });
}

export async function finalizeMarket(context: AuctionGearContext, options: AuctionGearOption[],
  baseline: GearPlanSimulation, leaders: string[][], signal: AbortSignal): Promise<AuctionEnhancementStageResult> {
  if (!context.coverage.discoveryComplete) throw new Error("search_not_ready");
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
  const candidates = {market:context.market.id,profile:context.profileFingerprint,validUntil:0,
    stage:{...stage,recommendations:rows}};
  const precise = rows.length ? await refineEnhancementLeaders(candidates,context,options,signal) : undefined;
  const fresh = precise ? await refreshEnhancementLeaders(precise,context,options,signal) : undefined;
  const recommendations = fresh?.stage.recommendations ?? [];
  for (const row of recommendations) {
    row.purchases = row.purchases.map(p=>({...p,currentItem:context.currentBySlot.get(p.slotType)}));
  }
  return {...stage,complete:false,searchLimited:true,traversal:undefined,reasons:[...reasons],
    status:recommendations.length ? "ready" : "unavailable",recommendations};
}
