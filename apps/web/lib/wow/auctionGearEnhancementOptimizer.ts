import { isCatalogChoice } from "./auctionEnhancementCatalog";
import { enchantPairTable, gearDomain, gearNumbers, gearReceiptRank, gearReceiptLeaders, symbols } from "./auctionGearCore";
import { createHash } from "node:crypto";
import { enhancementOrder, enhancementShortlist } from "./auctionEnhancementOrder";
import { midnightGemPrices } from "./auctionMidnightGemPrices";
import { combinedRingRatings90, ringScrollRating90 } from "./auctionRingRatings";
import { compareGearSimulationResults } from "./gearSimulation";
import { assertFreshMarket } from "./auctionMarket";
import { createExactCommodityPriceCache, type ExactCommodityPrices } from "./auctionGearCost";
import type { GearPlanSimulation } from "./auctionGearTypes";

export type Enhancement = { key: string; kind: "gem" | "enchant"; consumableItemId: number; simulationId: number;
  uniqueEquipped?: boolean; profession?: { id: number; rank: number }; category?: { id: string; limit: number } };
export type EnhancementCharacter = { professions?: Record<string, number> };
export type EnhancementSlot = { slotType: string; variantKey: string; metadataKey: string; owned: boolean;
  sockets: readonly { key: string; type: string }[];
  installed?: { enchant?: Enhancement; gems: readonly (Enhancement | null)[] };
  /** Owned equipment is preserved unless this explicit opt-in is set. */
  allowOwnedChanges?: boolean; ownedItemId?: number };
export type EnhancementResolution = { verified: false; reason: string } | { verified: true;
  enchantApplicable: boolean; enchantChoices: readonly Enhancement[]; gemChoices: Record<string, readonly Enhancement[]>; coverageGaps?: readonly string[] };
export type EnhancementCatalog = { version: string; complete: boolean;
  resolve: (slot: EnhancementSlot, character: EnhancementCharacter) => EnhancementResolution };
/** Only changed positions are written to the owned armory instance. */
export type OwnedAuctionGearChange = { slotType: string; itemId: number; enchantId?: number; gems: { index: number; itemId: number }[] };
export type PricedEnhancementConfiguration = { key: string;
  previewAlternatives?: PricedEnhancementConfiguration[]; slots: { slotType: string; variantKey: string; enchantId: number; gemIds: number[] }[];
  ownedChanges?: OwnedAuctionGearChange[];
  consumables: { itemId: number; kind: "gem" | "enchant"; quantity: number; quotedCopper: number | null; levels: { unitCopper: number; quantity: number }[]; missingQuantity: number }[];
  itemsCopper: number; totalCopper: number | null; fullyEnhanced: boolean;
  status: "priced" | "price_unknown" | "market_unverified" | "over_budget";
  sourceUpdatedAt: string | null };
type MeasuredConfiguration = { configuration: PricedEnhancementConfiguration; simulation: GearPlanSimulation };
export type ValuePrecisionContenders<T> = { lower?: T; upper?: T };

/** Order priced configurations with positive gains against the same baseline. */
export function compareAuctionEnhancementValue(a: MeasuredConfiguration, b: MeasuredConfiguration, baselineDps: number) {
  return gearReceiptRank(a,b,"value",baselineDps);
}

/** Cost / gain depends on the shared baseline. Nominate the best receipt at
 * either end of its screening interval for an independent finalist measurement.
 * These nominations never exclude a configuration from enumeration. */
export function trackValuePrecision<T>(best: ValuePrecisionContenders<T>, candidate: T,
  measured: (value: T) => MeasuredConfiguration, baseline: GearPlanSimulation) {
  const row = measured(candidate);
  for (const side of ["lower", "upper"] as const) {
    const prior = best[side];
    if (gearReceiptRank(row,prior ? measured(prior) : undefined,side,baseline.dps,baseline.dpsError)<0)
      best[side] = candidate;
  }
}

export type EnhancementCheckpoint = { version: 1; inputKey: string; nextConfiguration: number;
  /** Authoritative decimal cursor for exhaustive traversal; JSON preserves every digit. */
  exactNextConfiguration?: string;
  /** Earlier checkpoints compacted only unavailable commodities. */
  screenCoverageProbed?: true;
  weightedOrder?: true;
  ringPricePruning?: { branches: string; configurations: string };
  /** Older cursors continue with their original single-ring price guards. */
  pairedRingPrices?: true;
  pairedNeckPrices?: true;
  ringNeckPricePairs?: true;
  pairedScrollPrices?: true;
  midnightGemPrices?: true;
  mixedMidnightPrices?: true;
  tiedMidnightGems?: true;
  twoGemWitnesses?: true;
  weaponGemPrices?: true;
  tiedJewelryReceipts?: true | "ring_and_gem";
  jewelryTiePruning?: { branches: string; configurations: string };
  bareOwnedRingRatings?: true;
  pairedArmorPrices?: true;
  armorPricePruning?: { branches: string; configurations: string };
  pricedAxes?: true | "within_budget" | "equivalent_scrolls" | "equivalent_gems" | "conditional_ring_gems" | "combined_ring_cost";
  cache: Record<string, GearPlanSimulation>; totalSimulations?: number; traversalSteps?: number; seedSelections?: number[][]; nextSeed?: number; reasons?: string[];
  confirmed?: { configuration: PricedEnhancementConfiguration; simulation: GearPlanSimulation };
  valuePrecision?: ValuePrecisionContenders<MeasuredConfiguration>;
  bestValueConfirmed?: { configuration: PricedEnhancementConfiguration; simulation: GearPlanSimulation };
  bestDpsConfirmed?: { configuration: PricedEnhancementConfiguration; simulation: GearPlanSimulation };
  bestMeasuredDps?: { configuration: PricedEnhancementConfiguration; simulation: GearPlanSimulation };
  secondMeasuredDps?: { configuration: PricedEnhancementConfiguration; simulation: GearPlanSimulation };
  thirdMeasuredDps?: { configuration: PricedEnhancementConfiguration; simulation: GearPlanSimulation };
  finalists?: { configuration: PricedEnhancementConfiguration; simulation: GearPlanSimulation }[] };
export type EnhancementOptimizerInput = { slots: readonly EnhancementSlot[]; catalog: EnhancementCatalog; character: EnhancementCharacter;
  prices: { prices: ExactCommodityPrices; sourceUpdatedAt: string | null }; itemsCopper: number; budgetCopper: number;
  simulationIdentity: string; signal: AbortSignal;
  preview?: boolean;
  marketPass?: "single" | "sample" | "expand";
  onLargeMarket?: () => void;
  estimateRatings?: (net: number[]) => number | undefined;
  simulationCache?: Record<string, GearPlanSimulation>;
  /** Enumerate every supported priced configuration, including partial and bare. */
  exhaustive?: boolean;
  ratingRingSlots?: ReadonlySet<string>;
  preciseReceiptKey?: (configuration: PricedEnhancementConfiguration) => string;
  ratingOwnedNeck?: boolean;
  useMidnightGemPrices?: () => boolean;
  pruneMixedMidnightPrices?: boolean;
  pruneTiedMidnightGems?: boolean;
  twoGemWitnesses?: boolean;
  pruneWeaponGemPrices?: boolean;
  ringNeckPricePairs?: boolean;
  bareRingScrolls90?: boolean;
  bareOwnedRingRatings?: ReadonlySet<string>;
  bareArmorSlots90?: ReadonlySet<string>;
  purchasedEnchantEffect?: (slotType: string, id: number) => number | undefined;
  purchasedGemEffect?: (slotType: string, id: number, enchantId: number) => number | undefined;
  ownedGemEffect?: (slotType: string, id: number, enchantId: number) => number | undefined;
  onMeasured?: (configuration: PricedEnhancementConfiguration, simulation: GearPlanSimulation) => void;
  valuePrecision?: boolean;
  objective?: "dps" | "value"; baselineDps?: number; baseline?: GearPlanSimulation;
  simulate: (configuration: PricedEnhancementConfiguration, signal: AbortSignal) => Promise<GearPlanSimulation>;
  shouldYield?: () => boolean; onCacheHit?: () => void; checkpoint?: EnhancementCheckpoint;
  /** Runtime worker capacity; never part of the durable traversal identity. */
  simulationConcurrency?: 1 | 2;
  remainingScreenComparisons?: () => number;
  onPricedScreenWitness?: (configuration: PricedEnhancementConfiguration) => void;
  /** Maximum candidates per native request confirmed by this worker. */
  simulationBatchSize?: number;
  /** Worker can import owned item edits independently for each profileset. */
  simulationOwnedBatch?: boolean;
  /** Preserve validated completed siblings on interruption; cursor stays put. */
  onCheckpoint?: (checkpoint: EnhancementCheckpoint) => void;
  limits?: { configurations?: number; simulations?: number; finalists?: number }; now?: number };
export type EnhancementOptimizerResult = { checkpoint: EnhancementCheckpoint; complete: boolean; searchLimited: boolean; catalogComplete: boolean;
  visited: number; simulations: number; reasons: string[];
  configurations: PricedEnhancementConfiguration[];
  finalists: { configuration: PricedEnhancementConfiguration; simulation: GearPlanSimulation }[] };

const canonical = (value: unknown): unknown => {
  // Repeated catalog records occur in both resolutions and axes. Reuse their
  // canonical form only during this synchronous hash, never across a retry or
  // quote/profile mutation. The resulting JSON and checkpoint keys stay exact.
  const objects = new WeakMap<object, unknown>(), orders = new Map<string, string[]>();
  const visit = (current: unknown): unknown => {
    if (!current || typeof current !== "object") return current;
    // A price ladder can contain thousands of [unit, quantity] leaves.
    // Copy numeric pairs directly instead of indexing each in the object cache.
    if (Array.isArray(current) && current.length === 2 &&
        typeof current[0] === "number" && typeof current[1] === "number")
      return [current[0],current[1]];
    if (isCatalogChoice(current)) return current;
    const previous = objects.get(current);
    if (previous !== undefined) return previous;
    if (Array.isArray(current)) {
      const result = current.map(visit); objects.set(current, result); return result;
    }
    const keys = Object.keys(current), shape = JSON.stringify(keys);
    let ordered = orders.get(shape);
    if (!ordered) { ordered = keys.sort((a,b)=>a.localeCompare(b)); orders.set(shape, ordered); }
    const result: Record<string, unknown> = Object.create(null);
    objects.set(current, result);
    for (const key of ordered) result[key] = visit((current as Record<string, unknown>)[key]);
    return result;
  };
  return visit(value);
};
const hash = (value: unknown) => {
  const digest = createHash("sha256");
  const input = canonical(value) as Record<string,unknown>;
  const rows = input?.resolutions;
  if (!Array.isArray(rows) || !rows.length || Array.from(rows).some(r=>!r || typeof r!=="object" || Array.isArray(r)))
    return digest.update(JSON.stringify(input)).digest("hex");
  // Stream the public catalog lists without copying them into a large
  // temporary JSON string. Preserve the byte order of old checkpoints.
  const writeObject = (obj: object, child: (key:string,v:unknown)=>boolean) => {
    let separator = "{";
    for (const [key,v] of Object.entries(obj)) {
      if (v === undefined || typeof v === "function" || typeof v === "symbol") continue;
      digest.update(separator + JSON.stringify(key) + ":");
      separator = ",";
      if (!child(key,v)) digest.update(JSON.stringify(v));
    }
    digest.update(separator === "{" ? "{}" : "}");
  };
  const writeList = (list: unknown) => {
    if (!Array.isArray(list)) return false;
    digest.update(catalogJSON(list));
    return true;
  };
  writeObject(input,key=>{
    if (key !== "resolutions") return false;
    digest.update("[");
    rows.forEach((row,i)=>{
      if (i) digest.update(",");
      writeObject(row,(name,v)=>{
        if (name === "enchantChoices") return writeList(v);
        if (name !== "gemChoices" || !v || typeof v !== "object" || Array.isArray(v)) return false;
        writeObject(v,(_,list)=>writeList(list));
        return true;
      });
    });
    digest.update("]");
    return true;
  });
  return digest.digest("hex");
};

// Store only exact sequences of generated deeply frozen catalog rows.
// Prices, player records and mutable choice arrays never enter this cache.
const catalogs: {rows:object[];json:string}[] = [];
function catalogJSON(rows:object[]) {
  if (rows.length<8 || rows.length>4096) return JSON.stringify(rows);
  for (const entry of catalogs) {
    if (rows.length===entry.rows.length && entry.rows.every((row,i)=>row===rows[i])) return entry.json;
  }
  const json=JSON.stringify(rows);
  if (json.length<=262144 && Array.from(rows).every(row=>isCatalogChoice(row))) {
    if (catalogs.length===8) catalogs.shift();
    catalogs.push({rows:rows.slice(),json});
  }
  return json;
}
const positive = (value: number) => Number.isSafeInteger(value) && value > 0;

type Choice = { slot: number; socket: number | null; enhancement: Enhancement | null; retained: boolean };
type RingPairGuards = Map<Choice, { enchantAxis: number; enchants: Set<Choice> }>;

// Each row compares two (head, other slot) enchant pairs. At native level 90
// both sides add exactly the same integer stats, including stamina on boots.
// verify-rating-suffixes.py reads the pinned SimC data and checks every row.
const armorEnchantExchanges90 = {
  SHOULDER: [[0, 7971, 7989, 7970], [0, 7972, 7989, 7971], [0, 7973, 7989, 7972],
    [0, 8000, 8015, 7999], [0, 8001, 8015, 8000], [0, 8029, 7959, 8028], [0, 8030, 7959, 8029]],
  FEET: [[7958, 7962, 8014, 7992], [7958, 8018, 7988, 7992], [7988, 7962, 8014, 8018]],
} as const;

function costlierArmorPairs(axes: Choice[][], slots: readonly EnhancementSlot[], bare: ReadonlySet<string>,
  prices: ExactCommodityPrices) {
  const guards = new Map<Choice, {lowerAxis: number; lowerChoices: Set<Choice>}>();
  const head = axes.findIndex(a => a[0].socket === null && slots[a[0].slot].slotType === "HEAD");
  if (head < 0 || !bare.has("HEAD")) return guards;
  const data = enchantPairTable(axes,sku=>prices[sku]?.ladder[0]?.[0] ?? null);
  for (const [slot, exchanges] of Object.entries(armorEnchantExchanges90)) {
    if (!bare.has(slot)) continue;
    const other = axes.findIndex(a => a[0].socket === null && slots[a[0].slot].slotType === slot);
    if (other < 0) continue;
    const mask = gearNumbers(57,data,[head,other,...exchanges.flat()],axes[head].length*axes[other].length);
    // Sorted slot axes put FEET before HEAD before SHOULDER.
    for (let i=0;i<mask.length;i++) if (mask[i]) {
      const h = axes[head][Math.floor(i/axes[other].length)], o = axes[other][i%axes[other].length];
      const high = head>other ? h : o;
      const guard = guards.get(high) ?? {lowerAxis: Math.min(head,other),lowerChoices:new Set<Choice>()};
      guard.lowerChoices.add(head>other ? o : h);
      guards.set(high,guard);
    }
  }
  return guards;
}

type RingPriceOptions = {
  enchantAxis: number;
  gemAxis: number;
  byGem: Map<Choice, Map<Choice, { rating: number; lower: number }>>;
  paidUpper: number[];
  upper: number[];
};
type NeckGemPrices = {
  axis: number;
  byGem: Map<Choice, { rating: number; lower: number }>;
  upper: number[];
};
type JewelryPrices = { rings: RingPriceOptions[]; includeNeck: boolean; neck?: NeckGemPrices };
type PairedRingPrices = { axis: number; skips: (selected: Choice[]) => boolean };

/** The two verified bare hosts keep every socket and every other purchase
 * fixed. For ring-exclusive scrolls we can price both units of a shared SKU
 * exactly. Restricted or retained enchantments cannot witness a substitution. */
function costlierRingScrollPairs(axes: Choice[][], slots: readonly EnhancementSlot[],
  cost: (sku: number, quantity: number) => number | null) {
  const ringAxes = ["FINGER_1", "FINGER_2"].map(slot =>
    axes.findIndex(axis => axis[0].socket === null && slots[axis[0].slot].slotType === slot));
  const [first, second] = ringAxes;
  if (first < 0 || second <= first) return;
  const width = axes[second].length;
  const mask = gearNumbers(57,enchantPairTable(axes,cost,ringScrollRating90),ringAxes,axes[first].length*width);
  const guards = new Map<Choice, Set<Choice>>();
  for (let i=0;i<mask.length;i++) if (mask[i]) {
    const right = axes[second][i%width];
    const blocked = guards.get(right) ?? new Set<Choice>();
    blocked.add(axes[first][Math.floor(i/width)]);
    guards.set(right,blocked);
  }
  return guards.size ? {first, second, guards} : undefined;
}

/** Index native upper bounds only when a fully certified receipt reaches
 * this stride. Instance data on an unknown host cannot witness a swap. */
function jewelryIndex(left: number[], right: number[], neck: number[]) {
  const data = new Float64Array(left.length+right.length+neck.length);
  data.set(left);
  data.set(right,left.length);
  data.set(neck,left.length+right.length);
  return gearNumbers(59,data,[left.length/2,right.length/2],1+left.length*right.length/2+neck.length);
}

function pairedRingPriceGuard({ rings, neck }: JewelryPrices): PairedRingPrices | undefined {
  if (rings.length !== 2) return;
  const [left, right] = rings;
  if (!left.upper.length || !right.upper.length) return;
  let prices: Float64Array | undefined;
  return {
    axis: Math.min(left.enchantAxis, right.enchantAxis, neck?.axis ?? Infinity),
    skips(selected) {
      const a = left.byGem.get(selected[left.gemAxis])?.get(selected[left.enchantAxis]);
      const b = right.byGem.get(selected[right.gemAxis])?.get(selected[right.enchantAxis]);
      if (!a || !b) return false;
      const gem = neck?.byGem.get(selected[neck.axis]);
      prices ??= jewelryIndex(left.upper,right.upper,neck?.upper ?? []);
      return !!gearNumbers(60,prices,[1,a.rating,a.lower,b.rating,b.lower,gem?.rating ?? NaN,gem?.lower ?? NaN],1)[0];
    },
  };
}

function ringNeckPriceGuards(rings: RingPriceOptions[], neck: NeckGemPrices, axes: Choice[][], slots: readonly EnhancementSlot[]) {
  const guards = new Map<number, (selected: Choice[]) => boolean>();
  for (const ring of rings) {
    if (ring.gemAxis >= neck.axis) continue;
    // A bare worn ring has a separate finalist identity. Keep both receipts.
    const owned = slots[axes[ring.enchantAxis][0].slot].owned;
    const upper = owned ? ring.paidUpper : ring.upper;
    if (!upper.length) continue;
    let prices: Float64Array | undefined;
    guards.set(ring.enchantAxis, selected => {
      const enchant = selected[ring.enchantAxis];
      if (owned && !enchant.enhancement) return false;
      const a = ring.byGem.get(selected[ring.gemAxis])?.get(enchant);
      const b = neck.byGem.get(selected[neck.axis]);
      if (!a || !b) return false;
      prices ??= jewelryIndex(upper,[0,0],neck.upper);
      return !!gearNumbers(60,prices,[0,a.rating,a.lower,0,0,b.rating,b.lower],1)[0];
    });
  }
  return guards;
}

/** Removing both source purchases saves at least their first-unit prices. Adding
 * both replacements costs at most their last potentially required units. A
 * strict gap therefore holds for every completion, including shared stock. */
function markCostlierRingPairs(axes: Choice[][], slots: readonly EnhancementSlot[], ringSlots: ReadonlySet<string>,
  prices: ExactCommodityPrices, maximumMarginal: (id: number) => number, guards: RingPairGuards, unique: Set<string>, paired?: JewelryPrices, bareOwnedRings?: ReadonlySet<string>) {
  const allowed = (choice: Choice, owned: boolean) => {
    const e = choice.enhancement;
    // An unchanged owned socket or enchant may carry native instance data.
    // Comparing two explicit purchases removes the same installed effects.
    return !choice.retained && (!owned || e !== null) && (!e || (!e.category && !e.profession && !e.uniqueEquipped &&
      !unique.has(e.kind + ":" + e.simulationId) && (e.kind !== "gem" || e.consumableItemId === e.simulationId)));
  };
  function offers(axis: Choice[], owned: boolean) {
    return axis.flatMap(choice => {
      if (!allowed(choice,owned)) return [];
      const id = choice.enhancement?.consumableItemId;
      const sim = choice.enhancement?.simulationId ?? 0;
      const rating = choice.socket === null ? combinedRingRatings90(sim,0) : combinedRingRatings90(0,sim);
      if (!rating) return [];
      return [{choice, cells:[...rating,id ? prices[id].ladder[0][0] : 0,id ? maximumMarginal(id) : 0,Number(!!id)]}];
    });
  }
  for (const [axisIndex, axis] of axes.entries()) {
    const { slot, socket } = axis[0], target = slots[slot];
    if (paired?.includeNeck && target.slotType === "NECK" && socket === 0 && target.owned && target.ownedItemId &&
        target.allowOwnedChanges && target.sockets.length === 1 && target.sockets[0].type === "14" &&
        !target.installed?.enchant && !axes.some(other => other[0].slot === slot && other[0].socket === null)) {
      const neck: NeckGemPrices = { axis: axisIndex, byGem: new Map(), upper: [] };
      const gems = offers(axis,true);
      const rows = new Float64Array(7*(gems.length+1)); // identity scroll
      gems.forEach((g,i)=>rows.set(g.cells,7*i));
      const proof = gearNumbers(58,rows,[gems.length],5*gems.length);
      gems.forEach(({choice},i)=>{
        neck.byGem.set(choice,{rating:proof[5*i],lower:proof[5*i+1]});
        if (Number.isFinite(proof[5*i+3])) neck.upper.push(proof[5*i],proof[5*i+3]);
      });
      if (neck.upper.length) paired.neck = neck;
    }
    if (socket !== null || !ringSlots.has(target.slotType) || target.owned && !(target.allowOwnedChanges && target.ownedItemId) ||
        target.sockets.length !== 1 || target.sockets[0].type !== "14") continue;
    const enchantAxis = axisIndex;
    const socketAxis = axes[enchantAxis + 1];
    if (!socketAxis || socketAxis[0].slot !== slot || socketAxis[0].socket !== 0) continue;
    const gems = offers(socketAxis,target.owned);
    const enchants = offers(axis,target.owned && !bareOwnedRings?.has(target.slotType));
    const ring: RingPriceOptions | undefined = paired && (target.slotType === "FINGER_1" || target.slotType === "FINGER_2") ? {
      enchantAxis, gemAxis: enchantAxis + 1, byGem: new Map(), upper: [], paidUpper: [],
    } : undefined;
    if (paired && ring) paired.rings.push(ring);
    if (!gems.length || !enchants.length) continue;
    const rows = new Float64Array(7*(gems.length+enchants.length));
    gems.forEach((g,i)=>rows.set(g.cells,7*i));
    enchants.forEach((e,i)=>rows.set(e.cells,7*(gems.length+i)));
    const proof = gearNumbers(58,rows,[gems.length],5*gems.length*enchants.length);
    let p = 0;
    for (const {choice:gem} of gems) {
      const byEnchant = new Map<Choice,{rating:number;lower:number}>();
      if (ring) ring.byGem.set(gem,byEnchant);
      for (const {choice:enchant} of enchants) {
        const rating = proof[p++], lower = proof[p++], skip = proof[p++], upper = proof[p++], paid = proof[p++];
        if (ring) {
          if (lower >= 0) byEnchant.set(enchant,{rating,lower});
          if (Number.isFinite(upper)) ring.upper.push(rating,upper);
          if (Number.isFinite(paid)) ring.paidUpper.push(rating,paid);
        }
        if (!skip) continue;
        const skipped = guards.get(gem) ?? { enchantAxis, enchants: new Set<Choice>() };
        skipped.enchants.add(enchant);
        guards.set(gem, skipped);
      }
    }
  }
}

/** Keep a cheaper purchase only when even its last potentially required
 * unit costs strictly less than the first unit it replaces. Identical installed
 * enchants and certified gem pairs preserve combat in every other socket. */
function pruneCostlierEnhancements(axes: Choice[][], prices: ExactCommodityPrices, slots: readonly EnhancementSlot[],
  purchasedGemEffect: EnhancementOptimizerInput["purchasedGemEffect"],
  ownedGemEffect: EnhancementOptimizerInput["ownedGemEffect"],
  conditional: Map<Choice, { axis: number; enchants: Set<number> }> | undefined,
  ringSlots?: ReadonlySet<string>, pairGuards?: RingPairGuards,
  purchasedEnchantEffect?: EnhancementOptimizerInput["purchasedEnchantEffect"], paired?: JewelryPrices, bareOwnedRings?: ReadonlySet<string>) {
  // Upload each original position once. Even a restricted purchase can
  // consume the last cheap unit of a SKU needed by another socket.
  const table: number[] = [], ladders: number[] = [];
  const uploaded = new Set<number>(), enchantAxes = new Map<number,number>();
  for (const [index,axis] of axes.entries()) {
    const {slot,socket} = axis[0], target = slots[slot];
    if (socket === null) enchantAxes.set(slot,index);
    const gemEffect = target.owned ? ownedGemEffect : purchasedGemEffect;
    for (const choice of axis) {
      const e = choice.enhancement;
      const flags = Number(choice.retained) | (e?.uniqueEquipped ? 2 : 0) | (e?.profession || e?.category ? 4 : 0);
      let effect: number | undefined;
      if (e && !flags) {
        if (socket === null) effect = purchasedEnchantEffect?.(target.slotType,e.simulationId);
        else if (target.sockets.length === 1 && target.sockets[socket].type === "14" && e.consumableItemId === e.simulationId)
          effect = gemEffect?.(target.slotType,e.simulationId,0);
      }
      table.push(index,e?.consumableItemId ?? 0,socket === null ? 1 : 2,e?.simulationId ?? 0,flags,effect ?? NaN);
      if (!e || choice.retained || uploaded.has(e.consumableItemId)) continue;
      uploaded.add(e.consumableItemId);
      const ladder = prices[e.consumableItemId].ladder;
      const length = Math.min(axes.length,ladder.length);
      ladders.push(e.consumableItemId,length);
      for (let i=0;i<length;i++) ladders.push(ladder[i][0],ladder[i][1]);
    }
  }
  if (!table.length) return;
  const proof = gearNumbers(55,new Float64Array(table),ladders,table.length/2);
  const lastPrice = new Map<number,number>(), unique = new Set<string>();
  const dominated = new Set<Choice>();
  let removedGems = false, offset = 0;
  for (const axis of axes) {
    const {socket,slot} = axis[0], target = slots[slot];
    const candidates: number[] = [];
    let flagged = false;
    for (let i=0;i<axis.length;i++) {
      const e = axis[i].enhancement, row = (offset+i)*3;
      if (!e) continue;
      if (proof[row+2]) unique.add(e.kind + ":" + e.simulationId);
      if (!axis[i].retained) lastPrice.set(e.consumableItemId,proof[row]);
      if (proof[row+1]) candidates.push(i);
      if (proof[row+1] === 2) flagged = true;
    }
    const start = offset;
    offset += axis.length;
    if (!flagged) continue;
    const enchantAxis = socket === null ? undefined : enchantAxes.get(slot);
    if (enchantAxis === undefined) {
      for (const i of candidates) if (proof[(start+i)*3+1] === 2) dominated.add(axis[i]);
      if (socket !== null) removedGems = true;
      continue;
    }
    const certify = (target.owned ? ownedGemEffect : purchasedGemEffect)!;
    const enchants = axes[enchantAxis].map(c=>c.enhancement?.simulationId ?? 0);
    const matrix = new Float64Array(candidates.length*(3+enchants.length));
    let cursor = 0;
    for (const i of candidates) {
      const e = axis[i].enhancement!;
      matrix[cursor++] = table[(start+i)*6+5];
      matrix[cursor++] = prices[e.consumableItemId].ladder[0][0];
      matrix[cursor++] = proof[(start+i)*3];
      for (const id of enchants) matrix[cursor++] = certify(target.slotType,e.simulationId,id) ?? NaN;
    }
    const safe = gearNumbers(56,matrix,[enchants.length],candidates.length*(1+enchants.length));
    candidates.forEach((i,j)=>{
      const row = j*(1+enchants.length);
      if (safe[row]) { dominated.add(axis[i]); removedGems = true; }
      else if (conditional) {
        const ids = enchants.filter((_,k)=>safe[row+1+k]);
        if (ids.length) conditional.set(axis[i],{axis:enchantAxis,enchants:new Set(ids)});
      }
    });
  }
  if (dominated.size) {
    for (const [index, axis] of axes.entries()) axes[index] = axis.filter(c => !dominated.has(c));
  }
  if (ringSlots?.size && pairGuards) {
    markCostlierRingPairs(axes, slots, ringSlots, prices, id=>lastPrice.get(id)!, pairGuards, unique, paired, bareOwnedRings);
    if (pairGuards.size) return "combined_ring_cost";
  }
  return conditional?.size ? "conditional_ring_gems" : removedGems ? "equivalent_gems" : dominated.size ? "equivalent_scrolls" : undefined;
}
function measurement(value: GearPlanSimulation) {
  if (!Number.isFinite(value.dps) || value.dps <= 0 || !Number.isFinite(value.dpsError) || value.dpsError < 0 ||
      value.confidence !== 95 || !positive(value.iterations) || !value.engine.startsWith("SimulationCraft")) throw new Error("invalid_simulation_result");
  return { ...(value.simcModelWarningV1 === true ? {simcModelWarningV1: true as const} : {}),
    dps:value.dps, dpsError:value.dpsError, confidence:value.confidence, iterations:value.iterations, engine:value.engine };
}
function validateEnhancement(e: Enhancement, kind: Enhancement["kind"], retained = false) {
  if (e.kind !== kind || !e.key || (!positive(e.consumableItemId) && !(retained && e.consumableItemId === 0)) || !positive(e.simulationId) ||
      (e.uniqueEquipped !== undefined && typeof e.uniqueEquipped !== "boolean") ||
      (e.profession && (!positive(e.profession.id) || !Number.isSafeInteger(e.profession.rank) || e.profession.rank < 0)) ||
      (e.category && (!e.category.id || !positive(e.category.limit)))) throw new Error("invalid_enhancement_catalog");
}

/** Each translation refers to the same purchased SKU and native effect on
 * the other axis. Unavailable and installed options cannot be exchanged. */
function jewelryReceiptSwaps(axes: Choice[][], slots: readonly EnhancementSlot[], rings?: ReadonlySet<string>, neck?: boolean) {
  const shape: number[] = [], rows: number[] = [];
  let capacity = 2;
  for (const [axis,choices] of axes.entries()) {
    const {slot,socket} = choices[0], position = slots[slot].slotType;
    const eligible = rings?.has(position) || neck && position === "NECK" && socket !== null;
    shape.push(socket ?? -1,eligible ? choices.length : 0);
    if (!eligible) continue;
    for (let a=0;a<axis;a++) if (shape[2*a+1] && shape[2*a] === (socket ?? -1))
      capacity += 4+shape[2*a+1]+choices.length;
    for (const [index,choice] of choices.entries()) {
      const e = choice.enhancement;
      if (!e || choice.retained) continue;
      const rating = socket === null ? combinedRingRatings90(e.simulationId,0) : combinedRingRatings90(0,e.simulationId);
      if (rating) rows.push(axis,index,e.simulationId,e.consumableItemId);
    }
  }
  if (capacity === 2 || !rows.length) return;
  const table = gearNumbers(86,Float64Array.from(rows),shape,capacity);
  return table[0] ? table : undefined;
}

function enhancementSeeds(axes: Choice[][], indices: number[], preview: boolean,
  cost: (id: number, quantity: number) => number | null) {
  const rows: number[] = [];
  for (const axis of axes) {
    rows.push(axis.length);
    for (const {enhancement:e,retained} of axis) {
      rows.push(!e ? -2 : retained ? -1 : preview ? cost(e.consumableItemId,1) ?? 0 : 0);
    }
  }
  const seedRows = gearNumbers(34,new Float64Array(rows),[Number(preview),...indices],40*axes.length);
  const seeds: number[][] = [];
  for(let i=0;i<seedRows.length;i+=axes.length) seeds.push(Array.from(seedRows.subarray(i,i+axes.length)));
  return seeds;
}

// Recompute the same bounded prefix in both passes. Indices always refer
// to the complete priced axes, including empty and retained choices.
function marketSamples(axes: Choice[][], order: number[][] | undefined,
  cost: (id: number, quantity: number) => number | null) {
  const start = axes.map((_,i)=>order?.[i][0] ?? 0);
  const original = axes.map(axis=>axis.findIndex(c=>c.retained || !c.enhancement));
  const distinct = new Map<string,number[]>();
  for (const indices of [start,original,...enhancementSeeds(axes,start,true,cost)]) {
    distinct.set(indices.join(","),indices);
    if (distinct.size === 12) break;
  }
  return distinct;
}

/** Exact configuration evaluation, no additive stat/DPS approximation. Run once per equipment finalist.
 * Checkpoint is invalidated by market/rules/character changes; simulation cache identity includes exact installed configuration.
 */
export async function optimizeAuctionGearEnhancements(input: EnhancementOptimizerInput): Promise<EnhancementOptimizerResult> {
  const { catalog, character, signal } = input;
  const expand = input.marketPass === "expand";
  const exact = input.exhaustive === true;
  // Expansion shares the durable cursor and bounded cache with exhaustive
  // jobs. Keep the same unpruned axes and ranking policy as the first pass.
  const stream = exact || expand;
  const preview = !exact && input.preview === true;
  const splitMarket = input.marketPass === "sample" || expand;
  // A resumed ordinal must use exactly the same choices per socket and enchant.
  const pricedAxes = exact && (input.checkpoint ? input.checkpoint.pricedAxes : "within_budget");
  const remainingCopper = input.budgetCopper - input.itemsCopper;
  let hasUnaffordableChoice = false;
  const parallel = exact && input.simulationConcurrency === 2;
  const batchSize = input.simulationBatchSize ?? 0;
  const windowSize = parallel ? 2 * Math.max(1, batchSize) : 1;
  signal.throwIfAborted();
  const baseline = input.baseline ? measurement(input.baseline) : undefined;
  const baselineDps = baseline?.dps ?? input.baselineDps;
  const bounds = { configurations: input.limits?.configurations ?? 128, simulations: input.limits?.simulations ?? 1, finalists: input.limits?.finalists ?? 3 };
  if (!positive(bounds.configurations) || bounds.configurations > 1024 || !positive(bounds.simulations) || bounds.simulations > Math.max(12, windowSize) ||
      !Number.isInteger(batchSize) || batchSize < 0 || batchSize > 25 ||
      !positive(bounds.finalists) || bounds.finalists > 3 || !Number.isSafeInteger(input.itemsCopper) || input.itemsCopper < 0 ||
      !Number.isSafeInteger(input.budgetCopper) || input.budgetCopper < 0 || !input.simulationIdentity || !catalog.version ||
      (input.objective !== undefined && !["dps", "value"].includes(input.objective)) ||
      (input.exhaustive !== undefined && typeof input.exhaustive !== "boolean") ||
      (input.simulationConcurrency !== undefined && input.simulationConcurrency !== 1 && input.simulationConcurrency !== 2) ||
      (input.objective === "value" && (!Number.isFinite(baselineDps) || baselineDps! <= 0)) ||
      input.slots.length > 20) throw new Error("invalid_enhancement_input");
  const slots = [...input.slots].sort((a,b) => a.slotType.localeCompare(b.slotType));
  const commodityPrices = createExactCommodityPriceCache(input.prices.prices);
  if (new Set(slots.map(s => s.slotType)).size !== slots.length) throw new Error("duplicate_equipment_slot");
  const axes: Choice[][] = [], resolutions: EnhancementResolution[] = [], reasons = new Set<string>();
  for (const [slotIndex, slot] of slots.entries()) {
    if (!slot.variantKey || !slot.metadataKey || slot.sockets.length > 8 || new Set(slot.sockets.map(s=>s.key)).size !== slot.sockets.length ||
        (slot.installed && slot.installed.gems.length !== slot.sockets.length) || (!slot.owned && slot.installed)) throw new Error("invalid_enhancement_slot");
    const resolved = catalog.resolve(slot, character); resolutions.push(resolved);
    if (resolved.verified !== true) { reasons.add(resolved.reason); continue; }
    for (const gap of resolved.coverageGaps ?? []) reasons.add(gap);
    if (!resolved.enchantApplicable && slot.installed?.enchant) throw new Error("invalid_installed_enchant");
    const addAxis = (socket: number | null, options: readonly Enhancement[], installed: Enhancement | null) => {
      const kind = socket === null ? "enchant" : "gem";
      if (installed) validateEnhancement(installed, kind, true);
      const original: Choice = {slot:slotIndex,socket,enhancement:installed,retained:Boolean(installed)};
      if ((slot.owned && !slot.allowOwnedChanges) || !options.length) {
        axes.push([original]);
        return;
      }
      const ordered = [...options].sort((a,b)=>a.key.localeCompare(b.key));
      const rows = new Float64Array(4*ordered.length);
      let offset=0;
      for (const e of ordered) {
        validateEnhancement(e,kind);
        rows[offset++]=e.simulationId;
        rows[offset++]=e.consumableItemId;
        rows[offset++]=e.profession?.rank ?? -1;
        rows[offset++]=e.profession ? character.professions?.[String(e.profession.id)] ?? -1 : -1;
      }
      const eligible = gearNumbers(35,rows,[installed?.simulationId ?? 0],ordered.length);
      const prices = eligible.map(i=>commodityPrices.cost(ordered[i].consumableItemId,1) ?? -1);
      const mode = pricedAxes === true ? 1 : pricedAxes || preview ? 2 : 0;
      const selection = gearNumbers(36,prices,[mode,remainingCopper,Number(!!installed)],prices.length+2);
      if (selection[0]&1) reasons.add("price_unknown_or_insufficient_quantity");
      if (selection[0]&2) hasUnaffordableChoice=true;
      axes.push(Array.from(selection.subarray(1),index=>!index ? original :
        {slot:slotIndex,socket,enhancement:ordered[eligible[index-1]],retained:false}));
    };
    if (resolved.enchantApplicable) addAxis(null, resolved.enchantChoices, slot.installed?.enchant ?? null);
    for (const [index, socket] of slot.sockets.entries()) {
      if (!Object.hasOwn(resolved.gemChoices, socket.key)) { reasons.add("socket_compatibility_unverified"); continue; }
      addAxis(index, resolved.gemChoices[socket.key], slot.installed?.gems[index] ?? null);
    }
  }
  // Count before heuristic pruning. Keep every affordable axis when the
  // whole product fits one bounded pass, including retained and bare slots.
  const walkSmall = preview && !!input.marketPass &&
    axes.reduce((count, axis) => count * axis.length, 1) <= 128;
  if (preview && !walkSmall && !splitMarket) {
    const shortlist = enhancementShortlist(axes, slots, input.estimateRatings, commodityPrices.cost, remainingCopper);
    for (const [i, axis] of shortlist.entries()) axes[i] = axis;
  }
  const pairProofAllowed = !input.checkpoint || input.checkpoint.pairedRingPrices === true ||
    input.checkpoint.bareOwnedRingRatings === true || input.checkpoint.ringNeckPricePairs === true || pricedAxes === "combined_ring_cost";
  const pairGuards: RingPairGuards | undefined = exact && pairProofAllowed && input.ratingRingSlots?.size ? new Map() : undefined;
  const conditionalAllowed = pairProofAllowed || pricedAxes === "conditional_ring_gems";
  const gemProofAllowed = conditionalAllowed || pricedAxes === "equivalent_gems";
  const conditional = exact && (input.purchasedGemEffect || input.ownedGemEffect) && conditionalAllowed
    ? new Map<Choice, {axis: number; enchants: Set<number>}>() : undefined;
  const ringNeckPairs = input.ratingOwnedNeck && input.ringNeckPricePairs && (!input.checkpoint || input.checkpoint.ringNeckPricePairs);
  const bothRings = input.ratingRingSlots?.has("FINGER_1") && input.ratingRingSlots.has("FINGER_2") &&
    (!input.checkpoint || input.checkpoint.pairedRingPrices);
  const pairedRings: JewelryPrices | undefined = pairGuards && (bothRings || ringNeckPairs) ? {
    rings: [], includeNeck: !!ringNeckPairs || !!input.ratingOwnedNeck && (!input.checkpoint || input.checkpoint.pairedNeckPrices === true),
  } : undefined;
  const bareOwnedRings = exact && pairGuards && (!input.checkpoint || input.checkpoint.bareOwnedRingRatings) &&
    slots.some(slot => slot.owned && input.ratingRingSlots?.has(slot.slotType) && input.bareOwnedRingRatings?.has(slot.slotType))
    ? input.bareOwnedRingRatings : undefined;
  const compact = exact && (gemProofAllowed || pricedAxes === "equivalent_scrolls")
    ? pruneCostlierEnhancements(axes, input.prices.prices, slots, gemProofAllowed ? input.purchasedGemEffect : undefined,
        gemProofAllowed ? input.ownedGemEffect : undefined, conditional, input.ratingRingSlots, pairGuards, input.purchasedEnchantEffect, pairedRings, bareOwnedRings) : undefined;
  const pairedPrice = bothRings && pairedRings ? pairedRingPriceGuard(pairedRings) : undefined;
  const ringNeckGuards = ringNeckPairs && pairedRings?.neck ? ringNeckPriceGuards(pairedRings.rings, pairedRings.neck, axes, slots) : undefined;
  const scrollPairs = exact && pricedAxes && input.bareRingScrolls90 && (!input.checkpoint || input.checkpoint.pairedScrollPrices)
    ? costlierRingScrollPairs(axes, slots, commodityPrices.cost) : undefined;
  const armorGuards = exact && pricedAxes && input.bareArmorSlots90?.has("HEAD") && input.bareArmorSlots90.size > 1 &&
    (!input.checkpoint || input.checkpoint.pairedArmorPrices) ? costlierArmorPairs(axes, slots, input.bareArmorSlots90, input.prices.prices) : undefined;
  const preciseReceiptKey = exact && (!input.checkpoint || input.checkpoint.tiedJewelryReceipts)
    ? input.preciseReceiptKey : undefined;
  const swaps = preciseReceiptKey ? jewelryReceiptSwaps(axes,slots,input.ratingRingSlots,input.ratingOwnedNeck) : undefined;
  const scrollSwap = !!swaps && swaps[1] >= 0 && (!input.checkpoint || input.checkpoint.tiedJewelryReceipts === "ring_and_gem");
  const mixedMidnightPrices = input.pruneMixedMidnightPrices === true && (!input.checkpoint || input.checkpoint.mixedMidnightPrices === true);
  const weaponGemPrices = input.pruneWeaponGemPrices === true && (!input.checkpoint || input.checkpoint.weaponGemPrices === true);
  const midnight = exact && pricedAxes && input.useMidnightGemPrices && input.preciseReceiptKey &&
    (!input.checkpoint || input.checkpoint.midnightGemPrices)
    ? midnightGemPrices(axes, slots, commodityPrices.cost, c => Boolean(conditional?.has(c) || pairGuards?.has(c)), mixedMidnightPrices, weaponGemPrices) : undefined;
  const tiedMidnight = midnight && input.pruneTiedMidnightGems && (!input.checkpoint || input.checkpoint.tiedMidnightGems);
  const twoGemWitnesses = tiedMidnight && input.twoGemWitnesses && (!input.checkpoint || input.checkpoint.twoGemWitnesses);
  const neededRanks = twoGemWitnesses ? 2 : 3;
  const pairedNeck = !!pairedPrice && !!pairedRings?.neck;
  if (slots.some(s=>s.owned && !s.allowOwnedChanges)) reasons.add("owned_equipment_preserved");
  // Never reinterpret a persisted ordinal with a different permutation.
  const order = input.estimateRatings && (!input.checkpoint || input.checkpoint.weightedOrder)
    ? enhancementOrder(axes, slots, input.estimateRatings, commodityPrices.cost, remainingCopper, input.objective === "value")
    : undefined;
  const proofVersion = { combined_ring_cost: "priced-exhaustive-v7", conditional_ring_gems: "priced-exhaustive-v6", equivalent_gems: "priced-exhaustive-v5", equivalent_scrolls: "priced-exhaustive-v4" };
  const inputKey = hash({ traversal: compact ? proofVersion[compact] : pricedAxes === "within_budget" ? "priced-exhaustive-v3" : pricedAxes ? "priced-exhaustive-v2" : exact ? "priced-exhaustive-v1" : "priced-pruned-diverse-v4", slots, resolutions, catalog:catalog.version, character,
    ...(preview ? { previewAxes: axes.map(axis => axis.map(choice => choice.enhancement?.key ?? null)) } : {}),
    ...(order ? { order } : {}),
    ...(twoGemWitnesses ? {twoGemWitnesses:1} : {}),
    ...(tiedMidnight ? {tiedMidnightGems:1} : {}),
    ...(midnight ? {midnightGemPrices:1} : {}),
    ...(midnight?.weaponAxis !== undefined ? {weaponGemPrices:1} : {}),
    ...(midnight && mixedMidnightPrices ? {mixedMidnightPrices:1} : {}),
    ...(swaps ? { tiedJewelryReceipts: scrollSwap ? 2 : 1 } : {}),
    ...(bareOwnedRings ? { bareOwnedRingRatings: [...bareOwnedRings].sort() } : {}),
    ...(scrollPairs ? { pairedScrollPrices: 1 } : {}),
    ...(armorGuards?.size ? { pairedArmorPrices: [...input.bareArmorSlots90!].sort() } : {}),
    ...(pairedPrice ? { pairedRingPrices: 1 } : {}),
    ...(pairedNeck ? { pairedNeckPrices: 1 } : {}),
    ...(ringNeckGuards?.size ? { ringNeckPricePairs: 1 } : {}),
    ...(pairGuards?.size ? { costlierRingPairs: [...pairGuards].map(([gem, guard]) =>
      [gem.slot, gem.enhancement?.key ?? null, guard.enchantAxis, [...guard.enchants].map(c => c.enhancement?.key ?? null)]) } : {}),
    ...(conditional?.size ? { conditionalRingGems: [...conditional].map(([choice, guard]) =>
      [choice.slot, choice.socket, choice.enhancement!.simulationId, guard.axis, [...guard.enchants]]) } : {}),
    ...(walkSmall ? { smallMarket:1 } : {}),
    ...(input.marketPass ? {marketPass:input.marketPass} : {}),
    prices:exact || input.marketPass ? input.prices.prices : input.prices,
    ...(input.valuePrecision ? {valuePrecision:1} : {}), budget:input.budgetCopper, items:input.itemsCopper, objective:input.objective ?? "dps", baselineDps, baseline, identity:input.simulationIdentity, axes });
  if (input.checkpoint && (input.checkpoint.version !== 1 || input.checkpoint.inputKey !== inputKey)) throw new Error("enhancement_checkpoint_changed");
  const checkpoint: EnhancementCheckpoint = input.checkpoint ? structuredClone(input.checkpoint) : {
    version:1, inputKey, nextConfiguration:0, cache:{},
    ...(order ? { weightedOrder:true } : {}),
    ...(twoGemWitnesses ? {twoGemWitnesses:true} : {}),
    ...(tiedMidnight ? {tiedMidnightGems:true} : {}),
    ...(midnight ? {midnightGemPrices:true} : {}),
    ...(midnight?.weaponAxis !== undefined ? {weaponGemPrices:true} : {}),
    ...(midnight && mixedMidnightPrices ? {mixedMidnightPrices:true} : {}),
    ...(swaps ? {tiedJewelryReceipts:scrollSwap ? "ring_and_gem" : true} : {}),
    ...(bareOwnedRings ? {bareOwnedRingRatings:true} : {}),
    ...(scrollPairs ? {pairedScrollPrices:true} : {}),
    ...(armorGuards?.size ? {pairedArmorPrices:true} : {}),
    ...(pairedPrice ? {pairedRingPrices:true} : {}),
    ...(pairedNeck ? {pairedNeckPrices:true} : {}),
    ...(ringNeckGuards?.size ? {ringNeckPricePairs:true} : {}),
    ...(stream ? {exactNextConfiguration:"0", pricedAxes:compact ?? "within_budget"} : {}),
  };
  if (!Number.isSafeInteger(checkpoint.nextConfiguration) || checkpoint.nextConfiguration < 0) throw new Error("invalid_enhancement_checkpoint");
  if (stream && (typeof checkpoint.exactNextConfiguration !== "string" || checkpoint.exactNextConfiguration.length > 512 ||
    !/^(0|[1-9][0-9]*)$/.test(checkpoint.exactNextConfiguration))) throw new Error("invalid_enhancement_checkpoint");
  checkpoint.totalSimulations ??= 0;
  checkpoint.traversalSteps ??= 0;
  checkpoint.nextSeed ??= 0;
  if (![checkpoint.totalSimulations,checkpoint.traversalSteps,checkpoint.nextSeed].every(value=>Number.isSafeInteger(value)&&value!>=0)) throw new Error("invalid_enhancement_checkpoint");
  checkpoint.cache = {...input.simulationCache,...checkpoint.cache};
  const confirmedEntries=[checkpoint.valuePrecision?.lower,checkpoint.valuePrecision?.upper,checkpoint.confirmed,checkpoint.bestValueConfirmed,checkpoint.bestDpsConfirmed];
  for (const retained of [...confirmedEntries, ...(exact?[checkpoint.bestMeasuredDps,checkpoint.secondMeasuredDps,checkpoint.thirdMeasuredDps,...checkpoint.finalists??[]]:[])]) {
    if (!retained) continue;
    const simulation = measurement(retained.simulation), config = retained.configuration;
    if (!config || config.status !== "priced" || (!exact && !preview && !config.fullyEnhanced) || config.itemsCopper !== input.itemsCopper ||
      !Number.isSafeInteger(config.totalCopper) || Number(config.totalCopper) < input.itemsCopper || Number(config.totalCopper) > input.budgetCopper ||
      !checkpoint.cache[config.key] || JSON.stringify(measurement(checkpoint.cache[config.key])) !== JSON.stringify(simulation) ||
      baseline && (simulation.engine !== baseline.engine || confirmedEntries.includes(retained) &&
        (!compareGearSimulationResults(baseline, simulation).uncertainty.significant || simulation.dps <= baseline.dps))) {
      throw new Error("invalid_enhancement_checkpoint");
    }
  }
  const finalists = [...(checkpoint.finalists ?? [])];
  let confirmed = checkpoint.confirmed;
  let bestValueConfirmed = checkpoint.bestValueConfirmed, bestDpsConfirmed = checkpoint.bestDpsConfirmed;
  let bestMeasuredDps = checkpoint.bestMeasuredDps, secondMeasuredDps = checkpoint.secondMeasuredDps, thirdMeasuredDps = checkpoint.thirdMeasuredDps;
  for (const reason of checkpoint.reasons ?? []) if(!exact || reason!=="market_unverified")reasons.add(reason);
  const configurations: PricedEnhancementConfiguration[] = [];
  let simulations = 0, visited = 0;
  let marketVerified = true;
  try { assertFreshMarket({ sourceUpdatedAt:input.prices.sourceUpdatedAt ?? "" }, input.now); } catch { marketVerified = false; reasons.add("market_unverified"); }
  const clearRetained = () => { delete checkpoint.valuePrecision; finalists.length = 0; confirmed = bestValueConfirmed = bestDpsConfirmed = bestMeasuredDps = secondMeasuredDps = thirdMeasuredDps = undefined;
    checkpoint.finalists=[];checkpoint.confirmed=checkpoint.bestValueConfirmed=checkpoint.bestDpsConfirmed=checkpoint.bestMeasuredDps=checkpoint.secondMeasuredDps=checkpoint.thirdMeasuredDps=undefined;
    // Fresh quotes may reuse native measurements, but must rebuild all price-certified leaders.
    if(stream) { checkpoint.exactNextConfiguration="0"; delete checkpoint.ringPricePruning; delete checkpoint.jewelryTiePruning; }
  };
  if (!marketVerified) clearRetained();
  else if (exact || input.marketPass) for (const retained of [...finalists,checkpoint.valuePrecision?.lower,checkpoint.valuePrecision?.upper,confirmed,bestValueConfirmed,bestDpsConfirmed,bestMeasuredDps,secondMeasuredDps,thirdMeasuredDps]) {
    if(retained) retained.configuration.sourceUpdatedAt=input.prices.sourceUpdatedAt;
  }
  if (stream && !marketVerified) return {checkpoint,complete:true,searchLimited:true,catalogComplete:catalog.complete,visited,simulations,reasons:[...reasons],configurations,finalists:[]};
  if (resolutions.some(r=>!r.verified) || reasons.has("socket_compatibility_unverified")) return {checkpoint,complete:true,searchLimited:true,catalogComplete:catalog.complete,visited,simulations,reasons:[...reasons],configurations,finalists:[]};
  if (hasUnaffordableChoice) reasons.add("over_budget");
  const completeRules = resolutions.every(r => r.verified && !r.coverageGaps?.length);
  if (!exact && !preview && !completeRules) return {checkpoint,complete:true,searchLimited:true,catalogComplete:false,visited,simulations,reasons:[...reasons],configurations,finalists:[]};
  const widths = axes.map(axis=>axis.length);
  const domain = gearDomain(widths);
  const samples = splitMarket && !walkSmall ? marketSamples(axes,order,commodityPrices.cost) : undefined;
  if (samples && !expand) input.onLargeMarket?.();
  const prefix = samples && !expand ? [...samples.values()] : undefined;
  // The first pass already walked the entire product for small gear sets.
  const total = expand && walkSmall ? 0n : prefix ? BigInt(prefix.length) : BigInt(domain.count);
  const position = () => BigInt(stream ? checkpoint.exactNextConfiguration! : checkpoint.nextConfiguration);
  const moveTo = (next: bigint) => { if(stream) checkpoint.exactNextConfiguration=next.toString(); else checkpoint.nextConfiguration=Number(next); };
  const countStep = () => { checkpoint.traversalSteps=Math.min(Number.MAX_SAFE_INTEGER,checkpoint.traversalSteps!+1);visited++; };
  if ((stream || prefix) && position() > total) throw new Error("invalid_enhancement_checkpoint");
  const hasSeed = () => !stream && checkpoint.nextSeed! < (checkpoint.seedSelections?.length ?? 0);
  // Main traversal and lookahead use exactly the same compatibility, ladder
  // pricing and positional configuration construction. Lookahead has no cursor
  // or ranking effects and cannot certify a configuration out of order.
  // Only the slot edits vary during this traversal. Keep the canonical JSON
  // order of the existing SHA-256 receipt, including omitted optional fields.
  const header = JSON.stringify(canonical({catalog:catalog.version, identity:input.simulationIdentity, metadata:slots.map(s => s.metadataKey)}));
  const receiptHeader = createHash("sha256").update(header.slice(0, -1) + ',"slots":');
  const receiptKey = (edits: PricedEnhancementConfiguration["slots"]) => {
    const ordered = edits.map(({enchantId, gemIds, slotType, variantKey}) => ({enchantId, gemIds, slotType, variantKey}));
    return receiptHeader.copy().update(JSON.stringify(ordered)).update("}").digest("hex");
  };
  // Prepare the immutable catalog once. Different effects may purchase the
  // same consumable and share its whole price ladder across slots.
  const table: number[] = [];
  const pricesAt = new Map<number,number>();
  const category = symbols<string>();
  const guarded = Boolean(pairGuards?.size || scrollPairs || armorGuards?.size || conditional?.size);
  const rowOffsets = axes.map(axis=>axis.map(({enhancement:e,retained,slot})=>{
    let tier = 0;
    if (e && !retained) {
      const known = pricesAt.get(e.consumableItemId);
      if (known === undefined) {
        tier = table.length;
        pricesAt.set(e.consumableItemId,tier);
        table.push(...commodityPrices.tiers(e.consumableItemId,axes.length));
      } else tier = known;
    }
    const offset = table.length;
    table.push(e?.simulationId ?? 0,Number(e?.kind === "gem"),e?.consumableItemId ?? 0,Number(!!e?.uniqueEquipped),
      e?.category ? 1 + category(e.category.id) : 0,e?.category?.limit ?? 0,e?.profession?.rank ?? -1,
      e?.profession ? character.professions?.[String(e.profession.id)] ?? -1 : -1,
      Number(retained),Number(slots[slot].owned && !slots[slot].allowOwnedChanges),tier);
    if (guarded) table.push(0);
    return offset;
  }));
  // Immutable physical row offsets let the price walk apply proofs in
  // descending digit order before reporting an invalid lower suffix.
  if (guarded) {
    const offsets = new Map<Choice,number>();
    axes.forEach((axis,i)=>axis.forEach((choice,j)=>offsets.set(choice,rowOffsets[i][j])));
    for (const [choice,p] of offsets) {
      const first = table.length;
      const add = (low: number, kind: number, witnesses: Iterable<Choice>) => {
        const ids = Array.from(witnesses,c=>offsets.get(c)!).sort((a,b)=>a-b);
        if (!ids.length) return;
        if (table.length === first) { table[p+11] = first; table.push(0); }
        table[first]++;
        table.push(low,kind,ids.length,...ids);
      };
      const pair = pairGuards?.get(choice);
      if (pair) add(pair.enchantAxis,1,pair.enchants);
      const scrolls = scrollPairs?.guards.get(choice);
      if (scrolls) add(scrollPairs!.first,1,scrolls);
      const armor = armorGuards?.get(choice);
      if (armor) add(armor.lowerAxis,2,armor.lowerChoices);
      const gems = conditional?.get(choice);
      if (gems) add(gems.axis,0,axes[gems.axis].filter(c=>gems.enchants.has(c.enhancement?.simulationId ?? 0)));
    }
  }
  const catalogRows = new Float64Array(table);
  const argumentsForReceipt = [input.itemsCopper,input.budgetCopper,Number(completeRules)];
  const dynamicProofs = midnight || ringNeckGuards?.size || pairedPrice;
  const prepare = (indices: number[], configurationReasons: Set<string>):
    { valid: false; pruneAxis: number; ringPriceProof?: true; armorPriceProof?: true; jewelryTieProof?: true } | { valid: true; config: PricedEnhancementConfiguration } => {
    for (let i=0;i<axes.length;i++) argumentsForReceipt[i+3] = rowOffsets[i][indices[i]];
    const decision = gearNumbers(guarded ? 85 : 32,catalogRows,argumentsForReceipt,3+3*axes.length);
    // Dynamic proofs at a higher digit have priority. Static guards at
    // the same digit were always checked first in saved traversals.
    const last = decision[0] === -6 ? decision[3]+1 : decision[0] < 0 ? decision[1] : 0;
    const selected = dynamicProofs || decision[0] >= 0 ? axes.map((axis,i)=>axis[indices[i]]) : [];
    if (dynamicProofs) for (let axis = selected.length - 1; axis >= last; axis--) {
      // Every lower digit can vary without changing the purchases in this proof.
      if (axis === midnight?.axis && input.useMidnightGemPrices!()) {
        const cut = midnight.cutAxis(selected);
        if (cut !== undefined) return { valid: false, pruneAxis: cut, ringPriceProof: true };
      }
      if (ringNeckGuards?.get(axis)?.(selected) || axis === pairedPrice?.axis && pairedPrice.skips(selected))
        return { valid: false, pruneAxis: axis, ringPriceProof: true };
    }
    if (decision[0] === -6) return { valid:false, pruneAxis:decision[1],
      ...(decision[2] === 1 ? {ringPriceProof:true} : decision[2] === 2 ? {armorPriceProof:true} : {}) };
    if (decision[0] === -4) throw new Error("invalid_budget");
    if (decision[0] === -5) throw new Error("invalid_enhancement_catalog");
    if (decision[0] < 0) {
      if (decision[2]&1) configurationReasons.add("profession_unverified_or_insufficient");
      if (decision[2]&2) configurationReasons.add("price_unknown_or_insufficient_quantity");
      if (decision[2]&4) configurationReasons.add("over_budget");
      return {valid:false,pruneAxis:last};
    }
    const configurationSlots = slots.map(slot=>({slotType:slot.slotType,variantKey:slot.variantKey,enchantId:0,gemIds:slot.sockets.map(()=>0)}));
    const ownedChanges = new Map<string, OwnedAuctionGearChange>();
    for (const choice of selected) {
      const e = choice.enhancement;
      if (choice.socket === null) configurationSlots[choice.slot].enchantId = e?.simulationId ?? 0;
      else configurationSlots[choice.slot].gemIds[choice.socket] = e?.simulationId ?? 0;
      if (e && !choice.retained) {
        const slot = slots[choice.slot];
        if (slot.owned && slot.ownedItemId) {
          const change = ownedChanges.get(slot.slotType) ?? {slotType:slot.slotType,itemId:slot.ownedItemId,gems:[]};
          if (choice.socket === null) change.enchantId = e.simulationId;
          else change.gems.push({index:choice.socket,itemId:e.simulationId});
          ownedChanges.set(slot.slotType,change);
        }
      }
    }
    const fullyEnhanced = !!decision[2], totalCopper = decision[1];
    const consumables: PricedEnhancementConfiguration["consumables"] = [];
    for(let i=3;i<decision.length;i+=3) {
      const itemId=decision[i], quantity=decision[i+2];
      const quote = commodityPrices.quote(itemId,quantity);
      consumables.push({itemId,kind:decision[i+1] ? "gem" : "enchant",quantity,
        quotedCopper:quote.totalCopper,levels:quote.levels,missingQuantity:quote.missingQuantity});
    }
    const status = !marketVerified ? "market_unverified" : totalCopper > input.budgetCopper ? "over_budget" : "priced";
    const config: PricedEnhancementConfiguration = {key:receiptKey(configurationSlots),
      slots:configurationSlots,...(ownedChanges.size ? {ownedChanges:[...ownedChanges.values()]} : {}),consumables,itemsCopper:input.itemsCopper,totalCopper,fullyEnhanced,status,sourceUpdatedAt:input.prices.sourceUpdatedAt};
    return { valid: true, config };
  };
  const indicesAt = (at: bigint) => {
    if (prefix) return prefix[Number(at)];
    const indices = domain.position(String(at),true);
    return order ? indices.map((choice,digit)=>order[digit][choice]) : indices;
  };
  // A tie is resolved using the hash of the complete receipt. A winning
  // mirror of this receipt says nothing about another assignment of a lower
  // digit, so this proof skips exactly one configuration.
  // Local to a single traversal with fixed gear, prices and rank identity.
  // Lookahead and the cursor often revisit siblings from the same cohort.
  const tiedOrders = new Map<string, boolean>();
  const prepareReceipt: typeof prepare = input.preciseReceiptKey && (swaps || tiedMidnight) ? (indices, reasons) => {
    const result = prepare(indices, reasons);
    if (!result.valid || result.config.status !== "priced") return result;
    const rankKey = input.preciseReceiptKey!;
    let sourceKey: string | undefined;
    const wins = (other: number[]) => {
      const mirror = prepare(other, new Set());
      if (!mirror.valid || mirror.config.status !== "priced" || mirror.config.totalCopper !== result.config.totalCopper ||
          mirror.config.key.localeCompare(result.config.key) >= 0) return false;
      sourceKey ??= rankKey(result.config);
      return Boolean(sourceKey && rankKey(mirror.config) === sourceKey);
    };
    if (swaps) {
      const alternatives = gearNumbers(87,swaps,[Number(scrollSwap),...indices],2*swaps[0]*indices.length);
      for (let i=0;i<alternatives.length;i+=indices.length) {
        if (wins(Array.from(alternatives.subarray(i,i+indices.length))))
          return {valid:false, pruneAxis:0, jewelryTieProof:true};
      }
    }
    if (tiedMidnight && input.useMidnightGemPrices!()) {
      const positionKey = indices.join(",");
      let cut = tiedOrders.get(positionKey);
      if (cut === undefined) {
        const orders = midnight.tiedGemOrders(indices, neededRanks);
        if (!orders) return result;
        const siblings = [{position:positionKey, config:result.config}];
        for (const order of orders) {
          const mirror = prepare(order, new Set());
          if (mirror.valid && mirror.config.status === "priced" && mirror.config.totalCopper === result.config.totalCopper)
            siblings.push({position:order.join(","), config:mirror.config});
        }
        siblings.sort((a, b) => a.config.key.localeCompare(b.config.key));
        const betterRanks = new Set<string>();
        if (tiedOrders.size + siblings.length > 4096) tiedOrders.clear();
        for (const sibling of siblings) {
          // The public peak, preferred and value leaders each need one
          // preceding equal-score receipt. The runner-up and tied alternative
          // exclude only the peak's rank, so two distinct earlier ranks suffice.
          const dominated = betterRanks.size >= neededRanks;
          tiedOrders.set(sibling.position, dominated);
          if (!dominated) {
            const rank = rankKey(sibling.config);
            if (rank) betterRanks.add(rank);
          }
        }
        cut = tiedOrders.get(positionKey);
      }
      if (cut) return {valid:false, pruneAxis:0, jewelryTieProof:true};
    }
    return result;
  } : prepare;
  // A bounded scan can prove that the complete precise pass is mandatory
  // before submitting any of this layout's screening fights. An unpriced
  // configuration or duplicate finalist input provides no new witness.
  const remaining = input.remainingScreenComparisons?.();
  if (exact && input.onPricedScreenWitness && remaining && !checkpoint.screenCoverageProbed && position() === 0n && total > 1n && total >= BigInt(remaining)) {
    checkpoint.screenCoverageProbed = true;
    let at = 0n;
    for (let scanned = 0; scanned < 2 * remaining && at < total; scanned++) {
      if (scanned && scanned % 32 === 0) await new Promise<void>(resolve => setImmediate(resolve));
      signal.throwIfAborted();
      if (input.shouldYield?.()) break;
      const candidate = prepareReceipt(indicesAt(at), new Set());
      if (candidate.valid !== true) {
        at = domain.skipLowDigits(at,candidate.pruneAxis);
      } else {
        if (candidate.config.status === "priced") input.onPricedScreenWitness(candidate.config);
        at++;
      }
    }
  }
  const saveCheckpoint = () => {
    checkpoint.confirmed=confirmed;checkpoint.bestValueConfirmed=bestValueConfirmed;checkpoint.bestDpsConfirmed=bestDpsConfirmed;
    if (exact) { checkpoint.bestMeasuredDps = bestMeasuredDps; checkpoint.secondMeasuredDps = secondMeasuredDps; checkpoint.thirdMeasuredDps = thirdMeasuredDps; }
    checkpoint.finalists=finalists;checkpoint.reasons=[...reasons];
    if(stream) {
      const pinned=new Set([...finalists,checkpoint.valuePrecision?.lower,checkpoint.valuePrecision?.upper,confirmed,bestValueConfirmed,bestDpsConfirmed,bestMeasuredDps,secondMeasuredDps,thirdMeasuredDps]
        .flatMap(row=>row?[row.configuration.key]:[]));
      const recent=Object.keys(checkpoint.cache).filter(key=>!pinned.has(key)).slice(-Math.max(0,256-pinned.size));
      checkpoint.cache=Object.fromEntries([...recent,...pinned].map(key=>[key,checkpoint.cache[key]]));
    }
  };
  // Reuse only static receipts within this exact page. Dynamic price proofs
  // and rank callbacks can change after the first native lane completes.
  // Never publish speculative reasons or advance the durable cursor here.
  const ahead = parallel && !dynamicProofs && prepareReceipt === prepare
    ? new Map<bigint, { indices: number[]; receipt: ReturnType<typeof prepare>; reasons: Set<string> }>()
    : undefined;
  let prefetchedThrough: bigint | undefined;
  const previewLimit = walkSmall ? 128 : 12;
  let simulationLimit = expand ? bounds.configurations : walkSmall ? previewLimit : bounds.simulations;
  const measuredHere = new Set<string>();
  while ((hasSeed() || position() < total) && visited < bounds.configurations && (simulations < simulationLimit || prefetchedThrough !== undefined && position() <= prefetchedThrough) &&
    (stream || checkpoint.totalSimulations < previewLimit && checkpoint.traversalSteps < 4096)) {
    if(stream && visited && visited%32===0) await new Promise<void>(resolve=>setImmediate(resolve));
    if (signal.aborted && exact && simulations) {
      saveCheckpoint(); input.onCheckpoint?.(structuredClone(checkpoint));
    }
    signal.throwIfAborted();
    if (input.shouldYield?.()) break;
    const fromSeed = hasSeed();
    const at = position();
    const cached = ahead?.get(at);
    if (cached && ahead) {
      ahead.delete(at);
      for (const reason of cached.reasons) reasons.add(reason);
    }
    const indices: number[] = fromSeed ? checkpoint.seedSelections![checkpoint.nextSeed!] : cached?.indices ?? indicesAt(at);
    const advance = () => {
      if (fromSeed) checkpoint.nextSeed!++; else moveTo(position()+1n);
      countStep();
    };
    if (!stream && !Number.isSafeInteger(checkpoint.nextConfiguration + 1)) { reasons.add("configuration_limit"); checkpoint.traversalSteps = 4096; break; }
    if (expand && samples?.has(indices.join(","))) { advance(); continue; }
    const prepared: ReturnType<typeof prepare> = cached?.receipt ?? prepareReceipt(indices,reasons);
    if (prepared.valid !== true) {
      if (fromSeed || prefix) { advance(); continue; }
      const next = domain.skipLowDigits(position(),prepared.pruneAxis);
      if (!stream && next > BigInt(Number.MAX_SAFE_INTEGER)) { reasons.add("configuration_limit"); checkpoint.traversalSteps = 4096; break; }
      if (prepared.ringPriceProof || prepared.armorPriceProof || prepared.jewelryTieProof) {
        const key = prepared.jewelryTieProof ? "jewelryTiePruning" : prepared.armorPriceProof ? "armorPricePruning" : "ringPricePruning";
        const counts = checkpoint[key] ??= { branches: "0", configurations: "0" };
        counts.branches = (BigInt(counts.branches) + 1n).toString();
        counts.configurations = (BigInt(counts.configurations) + next - position()).toString();
      }
      moveTo(next);countStep();continue;
    }
    const { config } = prepared;
    const { fullyEnhanced, status } = config;
    // Construct cheaper controls with the same legality, installed effects,
    // canonical receipt and volume pricing as the original recommendation.
    if (preview && status === "priced" && config.consumables.length) {
      const controls = new Map<string, PricedEnhancementConfiguration>();
      for (const keep of [null, "gem", "enchant"]) {
        const reduced = axes.map((axis,i) => axis[indices[i]].enhancement?.kind === keep
          ? indices[i] : axis.findIndex(choice => choice.retained || !choice.enhancement));
        if (reduced.includes(-1)) continue;
        const alt = prepare(reduced, new Set());
        if (alt.valid && alt.config.status === "priced" && alt.config.key !== config.key)
          controls.set(alt.config.key, alt.config);
      }
      if (controls.size) config.previewAlternatives = [...controls.values()];
    }
    configurations.push(config);
    if (!fullyEnhanced) reasons.add("bare_configuration");
    if (status === "price_unknown") reasons.add("price_unknown_or_insufficient_quantity");
    // Exact metadata authorizes positional zeros. Legacy mode retains its full-fill contract.
    if (status === "priced" && (fullyEnhanced || exact || (preview && (config.consumables.length > 0 || (input.onMeasured && input.itemsCopper > 0))))) {
      let simulation = checkpoint.cache[config.key];
      if (!simulation) {
        const capacity = Math.min(windowSize, simulationLimit - simulations, input.remainingScreenComparisons?.() ?? Infinity);
        if (capacity <= 0) break;
        if (capacity === 1) {
          simulation = measurement(await input.simulate(structuredClone(config),signal));
          signal.throwIfAborted(); checkpoint.cache[config.key] = simulation; simulations++;
          checkpoint.totalSimulations=Math.min(Number.MAX_SAFE_INTEGER,checkpoint.totalSimulations+1);
        } else {
          const controller = new AbortController(), batchSignal = AbortSignal.any([signal, controller.signal]);
          const completed = new Map<string, GearPlanSimulation>();
          const pending: Promise<void>[] = [];
          const candidates = new Map([[config.key, config]]);
          const start = (candidate: PricedEnhancementConfiguration) => {
            const run = async () => {
              batchSignal.throwIfAborted();
              const measured = await input.simulate(structuredClone(candidate), batchSignal);
              batchSignal.throwIfAborted();
              const result = measurement(measured);
              if ((baseline && result.engine !== baseline.engine) || finalists.some(row => row.simulation.engine !== result.engine))
                throw new Error("simulation_version_changed");
              completed.set(candidate.key, result);
            };
            pending.push(run().catch(error => controller.abort(error)));
          };
          // Start the first native calculation before preparing the remaining
          // configurations. Submit the rest together so profilesets can coalesce.
          start(config);
          const ownedIdentity = input.simulationOwnedBatch ? undefined : JSON.stringify(config.ownedChanges);
          let next = position() + 1n;
          try {
            for (let scanned = 1; candidates.size < capacity && next < total && visited + scanned < bounds.configurations; scanned++) {
              if (scanned % 32 === 0) await new Promise<void>(resolve => setImmediate(resolve));
              if (batchSignal.aborted || input.shouldYield?.()) break;
              const pendingReasons = new Set<string>();
              const nextIndices = indicesAt(next);
              const candidate = prepareReceipt(nextIndices, pendingReasons);
              if (ahead && ahead.size < windowSize) ahead.set(next, {indices:nextIndices, receipt:candidate, reasons:pendingReasons});
              if (candidate.valid !== true) {
                next = domain.skipLowDigits(next,candidate.pruneAxis);
                continue;
              }
              if (candidate.config.status === "priced" && !checkpoint.cache[candidate.config.key] && !candidates.has(candidate.config.key)) {
                // Older workers can only vary purchased items within one profileset.
                const differentArmory = capacity > 2 && !input.simulationOwnedBatch && JSON.stringify(candidate.config.ownedChanges) !== ownedIdentity;
                if (!differentArmory || candidates.size === 1) {
                  candidates.set(candidate.config.key, candidate.config);
                  prefetchedThrough = next;
                }
                if (differentArmory) {
                  simulationLimit = simulations + candidates.size;
                  break;
                }
              }
              next++;
            }
            if (!batchSignal.aborted && !input.shouldYield?.()) {
              for (const candidate of candidates.values()) if (candidate !== config) start(candidate);
            } else {
              // Prepared but unsubmitted candidates remain at the durable cursor.
              prefetchedThrough = undefined;
            }
          } catch (error) { controller.abort(error); }
          await Promise.all(pending);
          const engines = new Set([...completed.values()].map(value => value.engine));
          if (engines.size > 1) {
            saveCheckpoint(); input.onCheckpoint?.(structuredClone(checkpoint));
            signal.throwIfAborted(); throw new Error("simulation_version_changed");
          }
          // Insert in traversal order even when the second native lane finishes
          // first. Uncertified facts survive aborts without skipping the cursor.
          for (const key of candidates.keys()) {
            const value = completed.get(key);
            if (!value) continue;
            checkpoint.cache[key] = value;
            measuredHere.add(key); simulations++;
            checkpoint.totalSimulations = Math.min(Number.MAX_SAFE_INTEGER, checkpoint.totalSimulations + 1);
          }
          if (batchSignal.aborted) {
            saveCheckpoint(); input.onCheckpoint?.(structuredClone(checkpoint));
            batchSignal.throwIfAborted();
          }
          simulation = checkpoint.cache[config.key]; measuredHere.delete(config.key);
        }
      } else { simulation = measurement(simulation); if(!measuredHere.delete(config.key))input.onCacheHit?.(); }
      try { assertFreshMarket({sourceUpdatedAt:input.prices.sourceUpdatedAt ?? ""}, input.now); }
      catch { config.status = "market_unverified"; marketVerified=false;clearRetained();reasons.add("market_unverified"); if(!stream)advance();break; }
      if (!stream && !walkSmall && !prefix && !checkpoint.seedSelections) {
        const seeds = enhancementSeeds(axes,indices,preview,commodityPrices.cost);
        checkpoint.seedSelections = seeds; checkpoint.nextSeed = 0;
      }
      if (finalists.some(f=>f.simulation.engine !== simulation.engine)) throw new Error("simulation_version_changed");
      if (baseline && baseline.engine !== simulation.engine) throw new Error("simulation_version_changed");
      const next = gearReceiptLeaders<MeasuredConfiguration>({configuration:config,simulation},
        [bestMeasuredDps,secondMeasuredDps,thirdMeasuredDps,bestValueConfirmed,bestDpsConfirmed,confirmed,
          checkpoint.valuePrecision?.lower,checkpoint.valuePrecision?.upper],
        finalists,baselineDps ?? 0,baseline?.dpsError ?? -1,input.objective === "value",exact,!!input.valuePrecision,bounds.finalists);
      const [first,second,third,value,dps,preferred,lower,upper] = next.leaders;
      bestMeasuredDps = first; secondMeasuredDps = second; thirdMeasuredDps = third;
      bestValueConfirmed = value; bestDpsConfirmed = dps; confirmed = preferred;
      if (lower) (checkpoint.valuePrecision ??= {}).lower = lower;
      if (upper) (checkpoint.valuePrecision ??= {}).upper = upper;
      if (exact || preview) input.onMeasured?.(config, simulation);
      finalists.splice(0,finalists.length,...next.finalists);
    }
    advance();
  }
  const exhaustive = !hasSeed() && position() >= total;
  const capped = !stream && !exhaustive && (checkpoint.totalSimulations >= previewLimit || checkpoint.traversalSteps >= 4096);
  if (capped) reasons.add("configuration_limit");
  saveCheckpoint();
  return {checkpoint,complete:exhaustive || capped || stream&&!marketVerified,
    searchLimited:preview || !exhaustive || !catalog.complete || exact&&(reasons.has("price_unknown_or_insufficient_quantity")||reasons.has("profession_unverified_or_insufficient")),
    catalogComplete:catalog.complete,visited,simulations,reasons:[...reasons],configurations,finalists};
}
