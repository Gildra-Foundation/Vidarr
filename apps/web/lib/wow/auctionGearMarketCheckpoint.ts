import { createHash } from "node:crypto";
import { auctionEnhancementCatalogInfo } from "./auctionEnhancementCatalog";
import { exactCommodityPrices } from "./auctionBrowserData";
import { assertFreshMarket } from "./auctionMarket";
import { newMarketCursor, type MarketCursor } from "./auctionGearMarketSeeds";
import type { AuctionGearContext } from "./auctionGearRunner";
import type { AuctionGearOption, GearPlanSimulation } from "./auctionGearTypes";
import type { AuctionEnhancementStageResult, AuctionEnhancementStageState } from "./auctionGearEnhancementStage";

type Row = AuctionEnhancementStageResult["recommendations"][number];
type Checkpoints = AuctionEnhancementStageState["checkpoints"];
export type MarketPage = {
  identity: string;
  cursor: MarketCursor;
  needsExpansion?: boolean;
  expanding?: boolean;
  sampleLeaders?: Row[];
  partial: Record<string, Checkpoints>;
  primary: Record<string, AuctionEnhancementStageResult>;
  prices: Record<string,string>;
  best: Row[];
  reasons: string[];
  evaluated: number;
};
export type MarketContinuation = {
  previous?: MarketPage;
  save: (page: MarketPage | undefined) => void;
  shouldYield?: () => boolean;
};

function identity(context: AuctionGearContext, options: AuctionGearOption[], baseline: GearPlanSimulation) {
  const hash = createHash("sha256");
  hash.update(JSON.stringify(["market-preview-v5",auctionEnhancementCatalogInfo.revision,context.market.id,
    context.profileFingerprint,context.input.selectedSlots,context.input.budgetCopper,context.input.scenario,
    context.input.combatPolicy,context.encounter,context.specId,context.loadout,baseline]));
  // Include input order: effect groups and tie-breaking depend on it. Hash
  // only the selected variant, never the entire catalog for every offer.
  for (const o of options) {
    const c = o.candidate;
    hash.update(JSON.stringify([o.id,o.auctionId,o.quantity,o.costCopper,o.variantKey,o.customization,
      c.itemId,c.slotType,c.itemClassId,c.itemSubclassId,c.inventoryType,c.eligible,c.constraints,
      c.variants.find(v=>v.key===o.variantKey)]));
  }
  return hash.digest("hex");
}

export async function openMarketPage(context: AuctionGearContext, options: AuctionGearOption[],
  baseline: GearPlanSimulation, signal: AbortSignal, continuation: MarketContinuation,
  fetchPrices: typeof exactCommodityPrices = exactCommodityPrices) {
  const key = identity(context,options,baseline);
  const old = continuation.previous;
  const prices: Record<string,string> = {};
  const initial: AuctionEnhancementStageState = {checkpoints:{}};
  let changed = false;
  const quote: typeof exactCommodityPrices = async (region,ids,request) => {
    const result = await fetchPrices(region,ids,request);
    assertFreshMarket({sourceUpdatedAt:result.sourceUpdatedAt ?? ""});
    for (const id of ids) {
      // Absence and depth matter just as much as the first available price.
      const digest = createHash("sha256").update(JSON.stringify(result.prices[id]?.ladder ?? [])).digest("hex");
      if (prices[id] && prices[id] !== digest) changed = true;
      prices[id] = digest;
    }
    return result;
  };
  if (old?.identity === key) {
    const ids = Object.keys(old.prices).map(Number);
    if (ids.length) {
      initial.quotedItemIds = ids;
      initial.quotes = await quote(context.character.region,ids,{refresh:true,signal});
    }
    let fresh = ids.every(id=>prices[id] === old.prices[id]);
    const primaryRows = Object.values(old.primary).flatMap(stage=>stage.recommendations);
    for (const row of [...old.best,...(old.sampleLeaders ?? []),...primaryRows]) {
      try { assertFreshMarket({sourceUpdatedAt:row.configuration.sourceUpdatedAt ?? ""}); }
      catch { fresh = false; }
    }
    if (fresh) return session(structuredClone(old));
  }
  if (old) continuation.save(undefined);
  return session({identity:key,cursor:newMarketCursor(),partial:{},primary:{},prices,best:[],reasons:[],evaluated:0});

  function session(page: MarketPage) {
    let nextSave = 0;
    function save(best: Row[], reasons: Set<string>, force = false) {
      if (!force && Date.now()<nextSave) return;
      nextSave = Date.now()+2000;
      if (changed) {
        reasons.add("purchase_quote_changed");
        continuation.save(undefined);
        return;
      }
      // Never publish a reference that a still-running lane can mutate.
      continuation.save(structuredClone({...page,prices,best,reasons:[...reasons]}));
    }
    return {page,initial,quote,save};
  }
}
