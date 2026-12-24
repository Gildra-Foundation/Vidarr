import { gearDomain, gearOffers } from "./auctionGearCore";
import { auctionEffectGroups, cheapestAuctionEffectSelection } from "./auctionGearEffects";
import { auctionGearSlots } from "./auctionGearSelection";
import type { AuctionGearContext } from "./auctionGearRunner";
import type { AuctionGearOption } from "./auctionGearTypes";
import { candidateLoadoutItem } from "./gearSimulation";
import { equipmentChecks } from "./gearCompatibility";

// Bound only the extra interactive pass. Larger markets still use their
// existing leaders and the separate resumable exhaustive traversal.
const maxPositions = 64;

export async function* smallMarketSeeds(
  context: Pick<AuctionGearContext, "input" | "loadout" | "specId">,
  options: AuctionGearOption[], signal: AbortSignal, shouldYield: () => boolean,
): AsyncGenerator<AuctionGearOption[], "complete" | "large" | "yielded"> {
  signal.throwIfAborted();
  const slots = [...(context.input.selectedSlots ?? auctionGearSlots)].sort();
  const {budgetCopper} = context.input;
  // Avoid hashing an entire large catalogue. Distinct slots and variants
  // form a lower bound before the exact constraints split those groups.
  const variants = new Set<string>();
  for (const option of options) {
    variants.add(JSON.stringify([option.candidate.slotType,option.variantKey]));
    if (variants.size >= maxPositions) return "large";
  }
  if (!options.length || !slots.length) return "complete";
  const offers = gearOffers(options,slots,context.specId,budgetCopper,true);
  const groups = auctionEffectGroups(offers,slots);
  const domain = gearDomain(groups.map(axis => axis.length + 1));
  if (BigInt(domain.count) > BigInt(maxPositions)) return "large";
  const compatible = equipmentChecks(context.loadout,offers.map(o=>candidateLoadoutItem(o.candidate)),context.specId,slots);
  const indices = new Map(offers.map((offer,i)=>[offer,i+context.loadout.length]));
  for (let i=1;i<Number(domain.count);i++) {
    signal.throwIfAborted();
    if (shouldYield()) return "yielded";
    const chosen = domain.position(String(i)).flatMap((digit,axis)=>digit ? [groups[axis][digit-1]] : []);
    const purchase = await cheapestAuctionEffectSelection(chosen,budgetCopper,signal);
    if (purchase && compatible(purchase.options.map(o=>indices.get(o)!))) yield purchase.options;
  }
  return "complete";
}
