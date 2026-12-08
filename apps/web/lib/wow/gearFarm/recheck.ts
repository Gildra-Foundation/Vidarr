import "server-only";
import { auctionVariantKey } from "../auctionItemVariant";
import type { AuctionOffer } from "../auctionMarket";
import { assertFreshMarket } from "../auctionMarket";
import { exactCommodityPrices } from "../auctionBrowserData";
import { getCharacterAuctionMarket } from "../auctionMarketProvider";
import type { BattleNetCharacter } from "../battleNetCharacters";
import type { FarmFinalist } from "./loadouts";
import type { AuctionGearOption } from "../auctionGearTypes";

export function sameListing(option: AuctionGearOption, current?: AuctionOffer) {
  return !!current && current.auctionId === option.auctionId && current.itemId === option.candidate.itemId &&
    current.quantity === option.quantity && current.buyoutCopper === option.costCopper &&
    auctionVariantKey(current) === option.variantKey;
}
export function basketCost(ladder: [number,number][], quantity: number) {
  if (!Number.isSafeInteger(quantity) || quantity <= 0) return;
  let cost = 0;
  for (const [price,available] of ladder) {
    if (!Number.isSafeInteger(price) || price <= 0 || !Number.isSafeInteger(available) || available <= 0) return;
    const take = Math.min(quantity,available);
    cost += take*price;
    quantity -= take;
    if (!quantity) return Number.isSafeInteger(cost) ? cost : undefined;
  }
}

// Never silently substitute another auction or keep an outdated price.
// A failed book only disqualifies plans that actually require that book.
export async function recheckFarmPlans(pool: FarmFinalist[], character: BattleNetCharacter, token: string, signal: AbortSignal) {
  const ids = new Set(pool.flatMap(p=>p.options.flatMap(o=>o.offer ? [o.offer.auctionId] : [])));
  const extras = new Set(pool.flatMap(p=>p.plan.consumables?.map(c=>c.itemId) ?? []));
  const [book,quotes] = await Promise.all([
    ids.size ? getCharacterAuctionMarket(character,token,{signal,refresh:true}).then(m=>{assertFreshMarket(m); return m;}).catch(()=>undefined) : undefined,
    extras.size ? exactCommodityPrices(character.region,[...extras],{signal,refresh:true}).then(m=>{
      assertFreshMarket({sourceUpdatedAt:m.sourceUpdatedAt ?? ""}); return m;
    }).catch(()=>undefined) : undefined,
  ]);
  signal.throwIfAborted();
  const listings = new Map<number,AuctionOffer>();
  for (const offer of book?.offers ?? []) if (ids.has(offer.auctionId)) listings.set(offer.auctionId,offer);
  const plans = pool.filter(p=>p.options.every(o=>!o.offer || sameListing(o.offer,listings.get(o.offer.auctionId))) &&
    (p.plan.consumables ?? []).every(c=>basketCost(quotes?.prices[c.itemId]?.ladder ?? [],c.quantity) === c.priceCopper));
  return {plans,updatedAt:book?.sourceUpdatedAt, removed:pool.length-plans.length, unavailable:ids.size>0 && !book};
}
