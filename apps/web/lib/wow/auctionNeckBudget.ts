import budget from "../../data/wow/auction-enhancements/neck-budget.json" with { type: "json" };
import type { AuctionItemReference } from "./auctionItemReference";
import type { AuctionOffer } from "./auctionMarket";
import { auctionVariantKey, type ResolvedAuctionVariant } from "./auctionItemVariant";

const rating = new Map([
  [32, "crit_rating"],
  [36, "haste_rating"],
  [40, "versatility_rating"],
  [49, "mastery_rating"],
]);
const publicStat = new Map([
  ["STAMINA", "stamina"],
  ["CRIT_RATING", "crit_rating"],
  ["HASTE_RATING", "haste_rating"],
  ["VERSATILITY", "versatility_rating"],
  ["MASTERY_RATING", "mastery_rating"],
]);
const levels: Record<number, number> = budget.levels;
const budgets: Record<number, number[]> = budget.budgets;
// Context -> tuning, difficulty bonus, audited upgrade tracks.
const tracks: Record<number, number[]> = {
  3: [7359, 13333, 12834, 12835],
  4: [7360, 13332, 12825],
  5: [7363, 13334, 12841, 12842, 12843],
  6: [7362, 13335, 12849, 12850, 12851, 12852],
};
function expected(offer: AuctionOffer, level: number, extra: number) {
  const factors = budgets[level];
  const first = rating.get(offer.modifiers.find((m) => m.type === 29)?.value ?? 0);
  const second = rating.get(offer.modifiers.find((m) => m.type === 30)?.value ?? 0);
  if (!factors || !first || !second || first === second) return;
  const [amount, stamina, combat] = factors;
  const value = (points: number, factor: number) => Math.round(points * amount * 0.0001 * factor);
  return {
    stamina: value(budget.allocation[0], stamina),
    [first]: value(budget.allocation[1], combat),
    [second]: value(budget.allocation[2], combat),
    ...(extra === 42 ? { speed_rating: value(budget.speed, combat) } : {}),
    ...(extra === 40 ? { avoidance_rating: value(budget.avoidance, combat) } : {}),
  };
}
function matches(offer: AuctionOffer, n: ResolvedAuctionVariant | undefined, level: number, extra = 6652) {
  const e = n?.enhancements;
  if (
    !n ||
    n.error ||
    offer.itemId !== budget.itemId ||
    n.itemId !== offer.itemId ||
    n.key !== auctionVariantKey(offer) ||
    n.weapon ||
    n.itemClassId !== 4 ||
    n.itemSubclassId !== 0 ||
    n.inventoryType !== 2 ||
    n.quality !== 4 ||
    n.requiredLevel !== 90 ||
    n.itemLevel !== level ||
    n.uniqueEquipped ||
    n.setId !== 0 ||
    n.nativeNoItemEffects !== true ||
    n.metadataVersion !== 3 ||
    e?.status !== "verified" ||
    e.socketCount !== 1 ||
    e.socketColors?.join(",") !== "14,0,0" ||
    e.socketBonusId !== 0 ||
    e.requiredProfessionId !== 0 ||
    e.requiredProfessionRank !== 0
  )
    return false;
  const stats = expected(offer, level, extra);
  return (
    !!stats &&
    Object.keys(n.stats).length === Object.keys(stats).length &&
    Object.entries(stats).every(([key, v]) => n.stats[key] === v)
  );
}
// A passing control authorizes inspecting variants only. Never promote it to a
// generic verified item ID or copy a preview level into a simulation.
export function scaledNeckControl(
  ref: AuctionItemReference | undefined,
  n: ResolvedAuctionVariant | undefined,
  engine: string,
) {
  if (
    engine !== "SimulationCraft 1210-01 · 18428cd" ||
    !ref ||
    ref.offer.itemId !== budget.itemId ||
    ref.itemLevel !== 219 ||
    ref.requiredLevel !== 90 ||
    ref.weapon ||
    ref.effects.length ||
    ref.offer.contextId !== 0 ||
    ref.offer.bonusIds.join(",") !== "13668" ||
    ref.offer.modifiers.length !== 2 ||
    !matches(ref.offer, n, budget.squish)
  )
    return false;
  const stats = expected(ref.offer, ref.itemLevel, 6652);
  return (
    !!stats &&
    ref.stats.length === 3 &&
    new Set(ref.stats.map((s) => s.type)).size === 3 &&
    ref.stats.every((s) => stats[publicStat.get(s.type) ?? ""] === s.value)
  );
}
export function scaledNeckVariant(offer: AuctionOffer, n: ResolvedAuctionVariant | undefined) {
  const track = tracks[offer.contextId];
  if (
    !track ||
    !n ||
    offer.itemId !== budget.itemId ||
    offer.modifiers.length !== 3 ||
    offer.bonusIds.length !== 5
  )
    return false;
  const [tuning, difficulty, ...upgrades] = track;
  const bonus = offer.bonusIds.find((id) => upgrades.includes(id));
  const extra = offer.bonusIds.includes(40) ? 40 : offer.bonusIds.includes(42) ? 42 : 6652;
  return (
    !!bonus &&
    [bonus, difficulty, extra, 10844, 13668].every((id) => offer.bonusIds.includes(id)) &&
    offer.modifiers.some((m) => m.type === 28 && m.value === tuning) &&
    n.nativeContentTuningV1?.join(",") === tuning + ",90" &&
    matches(offer, n, levels[bonus], extra)
  );
}
