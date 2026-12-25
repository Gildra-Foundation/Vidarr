import budget from "../../data/wow/auction-enhancements/trinket-budget.json" with { type: "json" };
import type { AuctionItemReference } from "./auctionItemReference";
import type { AuctionOffer } from "./auctionMarket";
import { auctionVariantKey, type ResolvedAuctionVariant } from "./auctionItemVariant";

type Host = {
  base: number;
  baseCurve: number;
  track: number;
  preview: number;
  required: number;
  quality: number;
  empty: boolean;
  alloc: Record<string, number>;
};
const hosts: Record<number, Host> = budget.hosts;
const tracks: Record<number, { points: number[][]; offset: number }> = budget.tracks;
const suffix: Record<number, number[]> = budget.suffix;
const keys: Record<number, string> = {
  3: "agility",
  4: "strength",
  5: "intellect",
  7: "stamina",
  32: "crit_rating",
  36: "haste_rating",
  40: "versatility_rating",
  49: "mastery_rating",
  71: "stragiint",
};

function levelAt(track: number, drop: number) {
  const { points, offset } = tracks[track];
  return roundedCurve(points, drop) + offset;
}

function roundedCurve(points: number[][], drop: number) {
  for (const [i, [end, value]] of points.entries()) {
    if (drop > end) continue;
    if (!i) return Math.round(value);
    const [start, base] = points[i - 1];
    return Math.round(base + ((value - base) * (drop - start)) / (end - start));
  }
  return Math.round(points[points.length - 1][1]);
}

function statsAt(host: Host, level: number, extra?: number[]) {
  const stats: Record<string, number> = {};
  const points = budget.points[level];
  if (points === undefined) return;
  const alloc = { ...host.alloc };
  if (extra) {
    if (extra[0] in alloc) return;
    alloc[extra[0]] = extra[1];
  }
  for (const [id, value] of Object.entries(alloc)) {
    const name = keys[Number(id)];
    if (!name) return;
    const multiplier = name.endsWith("_rating")
      ? budget.rating[level]
      : name === "stamina"
        ? budget.stamina[level]
        : 1;
    const amount = Math.round(value * points * 0.0001 * multiplier);
    if (amount) stats[name] = amount;
  }
  return stats;
}

function matches(
  offer: AuctionOffer,
  n: ResolvedAuctionVariant | undefined,
  host: Host,
  level: number,
  extra?: number[],
) {
  const e = n?.enhancements;
  if (
    !n ||
    n.error ||
    n.itemId !== offer.itemId ||
    n.key !== auctionVariantKey(offer) ||
    n.metadataVersion !== 3 ||
    n.itemLevel !== level ||
    n.requiredLevel !== host.required ||
    n.inventoryType !== 12 ||
    n.itemClassId !== 4 ||
    n.itemSubclassId !== 0 ||
    n.quality !== host.quality ||
    n.setId !== 0 ||
    n.weapon ||
    (n.nativeNoItemEffects === true) !== host.empty ||
    e?.status !== "verified" ||
    e.socketCount !== 0 ||
    e.socketColors?.join(",") !== "0,0,0" ||
    e.socketBonusId !== 0 ||
    e.requiredProfessionId !== 0 ||
    e.requiredProfessionRank !== 0
  )
    return false;
  const stats = statsAt(host, level, extra);
  return (
    !!stats &&
    Object.keys(stats).length === Object.keys(n.stats).length &&
    Object.entries(stats).every(([name, value]) => n.stats[name] === value)
  );
}

// A preview without a drop modifier uses the curve's lower endpoint in SimC.
// Independently validate the published stats at the published preview level.
export function scaledTrinketControl(
  ref: AuctionItemReference,
  n: ResolvedAuctionVariant | undefined,
  engine: string,
) {
  const offer = ref.offer,
    host = hosts[offer.itemId];
  if (
    !host ||
    engine !== "SimulationCraft 1210-01 · 18428cd" ||
    offer.contextId ||
    offer.modifiers.length ||
    offer.bonusIds.join(",") !== String(host.track) ||
    ref.weapon ||
    ref.itemLevel !== host.preview ||
    ref.requiredLevel !== host.required ||
    !matches(offer, n, host, levelAt(host.track, 0))
  )
    return false;
  const stats = statsAt(host, ref.itemLevel);
  if (!stats) return false;
  if (stats.stragiint) {
    stats.strength = stats.agility = stats.intellect = stats.stragiint;
    delete stats.stragiint;
  }
  return (
    ref.stats.length === Object.keys(stats).length &&
    new Set(ref.stats.map((s) => s.type)).size === ref.stats.length &&
    ref.stats.every(
      (s) => stats[s.type === "VERSATILITY" ? "versatility_rating" : s.type.toLowerCase()] === s.value,
    )
  );
}

// Only the drop and tuning modifiers are mechanical inputs for these lists.
// No inferred drop level, extra effects, sockets or missing controls.
export function matchesTrinketCurve(offer: AuctionOffer, n: ResolvedAuctionVariant | undefined) {
  const host = hosts[offer.itemId];
  if (
    !host ||
    !n ||
    offer.modifiers.length !== 2 ||
    !offer.bonusIds.includes(host.track) ||
    new Set(offer.bonusIds).size !== offer.bonusIds.length
  )
    return false;
  const drop = offer.modifiers.find((m) => m.type === 9)?.value,
    tuning = offer.modifiers.find((m) => m.type === 28)?.value;
  if (
    !drop ||
    !tuning ||
    !Number.isInteger(drop) ||
    drop < 1 ||
    drop > 90 ||
    !Number.isInteger(tuning) ||
    tuning < 1 ||
    tuning >= budget.caps.length
  )
    return false;
  const cap = budget.caps[tuning];
  if (cap < 0 || n.nativeContentTuningV1?.join(",") !== [tuning, cap].join(",")) return false;
  let extra: number[] | undefined;
  for (const id of offer.bonusIds) {
    if (id === host.track || id === 6652) continue;
    if (host.track !== 6654 || extra || !suffix[id]) return false;
    extra = suffix[id];
  }
  const level = levelAt(host.track, cap ? Math.min(drop, cap) : drop);
  return matches(offer, n, host, level, extra);
}

// SimC clamps even when the maximum is below the minimum. Retain the
// numerical check for offline comparisons but withhold these live offers.
const inverted = new Set<number>(budget.inverted);
export function verifiedType51Variant(offer: AuctionOffer, n: ResolvedAuctionVariant | undefined) {
  return !offer.modifiers.some((m) => m.type === 28 && inverted.has(m.value)) && matchesTrinketCurve(offer, n);
}

// Legacy type 13 sets the pre-squish level from modifier 9. Round once
// before applying curve 92181. The preview's type 51 list is not inherited.
const legacy: Record<number, number[][]> = budget.legacy;
const families: Record<number, number> = { 1812: 6654, 3915: 6658, 3959: 6660, 3960: 6660, 4760: 6658 };
function legacyVariant(offer: AuctionOffer, n: ResolvedAuctionVariant | undefined) {
  const host = hosts[offer.itemId];
  if (!host || host.baseCurve || !n) return false;
  if (!offer.bonusIds.length && !offer.modifiers.length) {
    return matches(offer, n, host, roundedCurve(budget.squish, host.base));
  }
  if (offer.modifiers.length !== 1) return false;
  const { type, value: drop } = offer.modifiers[0];
  if (type !== 9 || !Number.isInteger(drop) || drop < 1 || drop > 90) return false;
  let curve: number[][] | undefined, extra: number[] | undefined;
  for (const id of offer.bonusIds) {
    if (legacy[id] && families[id] === host.track && !curve) curve = legacy[id];
    else if (host.track === 6654 && suffix[id] && !extra) extra = suffix[id];
    else return false;
  }
  if (!curve) return false;
  const level = roundedCurve(budget.squish, roundedCurve(curve, drop));
  return matches(offer, n, host, level, extra);
}

export function scaledTrinketVariant(offer: AuctionOffer, n: ResolvedAuctionVariant | undefined) {
  return verifiedType51Variant(offer, n) || legacyVariant(offer, n);
}
