import { gearDomain, gearOffers } from "./auctionGearCore";
import { auctionEffectGroups, cheapestAuctionEffectSelection, type AuctionEffectGroup } from "./auctionGearEffects";
import { auctionGearSlots } from "./auctionGearSelection";
import type { AuctionGearContext } from "./auctionGearRunner";
import type { AuctionGearOption } from "./auctionGearTypes";
import { candidateLoadoutItem } from "./gearSimulation";
import { equipmentChecks } from "./gearCompatibility";

export type MarketCursor = { next: string; count?: string; pending: string[] };
export function newMarketCursor(): MarketCursor {
  // Position zero is the independently measured equipped baseline.
  return {next:"1",pending:[]};
}

function orderGroups(axis: AuctionEffectGroup[]) {
  // Scheduling only. All physical receipts stay available to joint allocation.
  const ranked = axis.map(group => {
    const first = group.options[0];
    const variant = first.candidate.variants.find(v=>v.key===first.variantKey);
    return {group,level:variant?.itemLevel ?? 0,id:first.id,
      cost:group.options.reduce((min,o)=>Math.min(min,o.costCopper),Infinity)};
  });
  ranked.sort((a,b)=>b.level-a.level || a.cost-b.cost || a.id.localeCompare(b.id));
  return ranked.map(row=>row.group);
}

// Each yielded position remains pending until its lane has committed the
// enhancement measurements. A faster lane cannot skip an unfinished sibling.
export async function* marketSeeds(
  context: Pick<AuctionGearContext, "input" | "loadout" | "specId">,
  options: AuctionGearOption[], signal: AbortSignal, shouldYield: () => boolean, cursor: MarketCursor,
) {
  signal.throwIfAborted();
  const slots = [...(context.input.selectedSlots ?? auctionGearSlots)].sort();
  const {budgetCopper} = context.input;
  if (!options.length || !slots.length) {
    cursor.count = "1";
    return "complete";
  }
  const offers = gearOffers(options,slots,context.specId,budgetCopper,true);
  const groups = auctionEffectGroups(offers,slots);
  const domain = gearDomain(groups.map(axis => axis.length + 1));
  const count = BigInt(domain.count);
  const layered = count > 64n;
  if (layered) for (const [i,axis] of groups.entries()) groups[i] = orderGroups(axis);
  const valid = (text: string) => typeof text === "string" && text.length <= domain.count.length &&
    /^[1-9]\d*$/.test(text) && BigInt(text) <= count;
  if ((cursor.count !== undefined && cursor.count !== domain.count) || !valid(cursor.next) ||
      !Array.isArray(cursor.pending) || cursor.pending.length > 2 || new Set(cursor.pending).size !== cursor.pending.length ||
      cursor.pending.some(p=>!valid(p) || BigInt(p)>=BigInt(cursor.next))) throw new Error("invalid_search_checkpoint");
  cursor.count = domain.count;
  const retry = cursor.pending.slice();
  const compatible = equipmentChecks(context.loadout,offers.map(o=>candidateLoadoutItem(o.candidate)),context.specId,slots);
  const indices = new Map(offers.map((offer,i)=>[offer,i+context.loadout.length]));
  let visited = 0;
  while (retry.length || BigInt(cursor.next)<count) {
    if (++visited%128 === 0) await new Promise<void>(resolve=>setImmediate(resolve));
    signal.throwIfAborted();
    if (shouldYield()) return "yielded";
    const saved = retry.shift();
    const position = saved ?? cursor.next;
    const digits = layered ? domain.marketPosition(BigInt(position)) : domain.position(position);
    const chosen = digits.flatMap((digit,axis)=>digit ? [groups[axis][digit-1]] : []);
    const purchase = await cheapestAuctionEffectSelection(chosen,budgetCopper,signal);
    signal.throwIfAborted();
    const usable = purchase && compatible(purchase.options.map(o=>indices.get(o)!));
    if (!saved) cursor.next = String(BigInt(position)+1n);
    if (!purchase || !usable) {
      if (saved) throw new Error("invalid_search_checkpoint");
      continue;
    }
    if (!saved) cursor.pending.push(position);
    yield {options:purchase.options,position,commit() {
      cursor.pending = cursor.pending.filter(p=>p!==position);
    }};
  }
  return "complete";
}
