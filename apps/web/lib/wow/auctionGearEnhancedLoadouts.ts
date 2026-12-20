import { gearDomain, gearTraversal, gearNumbers, numericField, symbols } from "./auctionGearCore";
import { createHash } from "node:crypto";
import { auctionEffectGroupKey, auctionEffectGroups, cheapestAuctionEffectSelection, type AuctionEffectGroup } from "./auctionGearEffects";
import { auctionNativeItemOptions, ignoresItemContext, validAuctionItemContext, verifiedAuctionDropCurve } from "./gearItemModifiers";
import { auctionConflictingPurchaseSlot, auctionPlanCost } from "./auctionGearPlanner";
import { parseAuctionGearSlots } from "./auctionGearSelection";
import { prepareAuctionEquipment } from "./gearSimulation";
import type { GearLoadoutItem } from "./gearCompatibility";
import type { AuctionGearOption } from "./auctionGearTypes";

export type AuctionGearEnhancedLoadoutInput = {
  loadout: GearLoadoutItem[];
  engine?: string;
  nativeLotGroups?: 1 | 2 | 3 | 4 | 5;
  equipment: Record<string, unknown>;
  specId: number;
  options: AuctionGearOption[];
  selectedSlots: readonly string[];
  budgetCopper: number;
};
/** Points to the next complete assignment. Decimal strings keep large domains exact. */
export type AuctionGearEnhancedLoadoutState = {
  version: 2;
  nativeLotGroups?: 1 | 2 | 3 | 4 | 5;
  inputKey: string;
  cursor: number[];
  exhausted: boolean;
  visited: string;
};
export type AuctionGearEnhancedLoadout = {
  options: AuctionGearOption[];
  loadout: GearLoadoutItem[];
  spentCopper: number;
  remainingCopper: number;
  removedSlots: string[];
};
export type AuctionGearEnhancedLoadoutBatchOptions = {
  /** Includes invalid/over-budget assignments, so an empty batch is still bounded work. */
  maxAssignments: number;
  maxResults: number;
  signal: AbortSignal;
  shouldYield?: () => boolean;
};
export type AuctionGearEnhancedLoadoutBatch = {
  state: AuctionGearEnhancedLoadoutState;
  loadouts: AuctionGearEnhancedLoadout[];
  complete: boolean;
};

const incompatible = new Set([
  "auction_quantity_exceeded", "invalid_auction_selection", "invalid_budget",
  "equipment_slot_locked", "two_hand_offhand_conflict", "duplicate_equipment_slot",
  "unique_equipped_conflict", "offhand_weapon_not_supported", "candidate_slot_mismatch",
  "two_hand_requires_offhand_removal", "simulation_variant_not_found", "unsupported_item_modifiers",
  "invalid_enchant_for_slot", "invalid_gems_for_slot", "equipment_constraints_unverified",
]);

/** Keep different enhancement domains separate even when the bare native change
 * is identical. Socket order matters for the eventual native gem assignment. */
function enhancedGroupKey(option: AuctionGearOption, engine: string | undefined, version?: 1 | 2 | 3, compareFinalists = false) {
  const variant = option.candidate.variants.find(variant => variant.key === option.variantKey)!;
  const metadata = variant.resolution?.enhancements;
  const native = engine && variant.resolution?.engine === engine && variant.resolution.metadataVersion === 3 &&
    metadata?.status === "verified" && validAuctionItemContext(variant.contextId) && !option.customization;
  // With no socket or supplied bonus list, the pinned enchant table cannot
  // introduce a handler for drop level or content tuning (verify-unused-scaling.py).
  const socketless = native && metadata.socketCount === 0 && metadata.socketBonusId === 0 &&
    Array.isArray(metadata.socketColors) && metadata.socketColors.length === 3 && metadata.socketColors.every(color => color === 0);
  // Ordinary prismatic gems and enchants cannot introduce another scaling
  // handler via this DBC's enchantment programs (verify-unused-scaling.py).
  const prismatic = native && Array.isArray(metadata.socketColors) && metadata.socketColors.length === 3 &&
    metadata.socketColors.every(color => color === 0 || color === 14);
  const curve = version === 3 && prismatic && variant.resolution?.nativeDropCurveV1;
  const cap = compareFinalists && prismatic && variant.bonusIds.length > 0 && variant.resolution?.nativeContentTuningV1;
  const scaling = curve ? "drop-curve" : cap ? "tuning-cap" : version !== 1 && !!socketless;
  return JSON.stringify([auctionEffectGroupKey(option, native ? engine : undefined, false, scaling), native ? null : option.variantKey, option.candidate.itemClassId,
    option.customization?.enchantId, variant.itemLevel, variant.resolution?.metadataVersion, metadata?.status,
    ...(metadata?.status === "verified" ? [metadata.socketColors, metadata.socketCount, metadata.socketBonusId,
      metadata.requiredProfessionId, metadata.requiredProfessionRank,
      variant.resolution?.effectsVerified === true && variant.resolution.effects?.length === 0] : [])]);
}

/** Both native scaling handlers read only the resolved cap. This identity
 * is for combat comparisons. Keep every receipt in the traversal so equal-price
 * configurations still use their original tie-break keys. */
export function enhancedFinalistOptionKey(option: AuctionGearOption, engine: string) {
  const variant = option.candidate.variants.find(v => v.key === option.variantKey);
  const resolution = variant?.resolution;
  if (!variant || !resolution?.nativeContentTuningV1 || resolution.engine !== engine || !variant.bonusIds?.length ||
      option.customization || resolution.metadataVersion !== 3 || resolution.enhancements?.status !== "verified") return;
  const colors = resolution.enhancements.socketColors;
  if (colors?.length !== 3 || !colors.every(color => color === 0 || color === 14)) return;
  const native = auctionNativeItemOptions(variant, engine, false, resolution.nativeContentTuningV1);
  if (!("contentTuningCap" in native)) return;
  return enhancedGroupKey(option, engine, 3, true);
}

/** A type-28 modifier can be substituted only when it resolves to the same
 * native cap. The complete metadata and non-tuning inputs must still agree
 * for the bare finalist, every permitted enchant and every later purchase. */
function cappedEquipmentKey(option: AuctionGearOption, engine: string) {
  const variant = option.candidate.variants.find(v => v.key === option.variantKey);
  const resolution = variant?.resolution;
  if (!variant || !resolution?.nativeContentTuningV1 || resolution.nativeNoItemEffects !== true ||
      resolution.enhancements?.status !== "verified" || resolution.enhancements.socketCount !== 0 ||
      (option.candidate.itemClassId !== 2 && option.candidate.itemClassId !== 4) ||
      ["NECK", "FINGER_1", "FINGER_2", "TRINKET_1", "TRINKET_2"].includes(option.candidate.slotType)) return;
  const alias = enhancedFinalistOptionKey(option, engine);
  if (!alias) return;
  const proof: Record<string, unknown> = { ...resolution, nativeContentTuningV1: resolution.nativeContentTuningV1[1] };
  for (const kind of ["nativeDropCurveV1", "nativeArmorCurveV1", "nativeWeaponCurveV1"] as const) {
    const curve = resolution[kind];
    if (!curve) continue;
    const level = verifiedAuctionDropCurve(variant.modifiers ?? [], curve);
    if (level === undefined) return;
    proof[kind] = [curve[0], level];
  }
  return JSON.stringify([alias, variant.bonusIds, variant.modifiers?.filter(m => m.type !== 28), proof]);
}

function cheaperCappedLots(axes: AuctionEffectGroup[][], engine: string, handFamilies?: Map<AuctionEffectGroup, AuctionEffectGroup>) {
  const flat = axes.flat();
  const buckets=symbols<string>(), variants=symbols<string>(), slots=symbols<string>(), families=symbols<string>();
  slots("MAIN_HAND"); slots("OFF_HAND");
  const possible=Float64Array.from(flat,group=>{
    const first=group.options[0], variant=first.candidate.variants.find(v=>v.key===first.variantKey);
    return variant?.resolution?.nativeContentTuningV1
      ? 1+buckets(JSON.stringify([first.candidate.slotType,first.candidate.itemId,variant.itemLevel,variant.bonusIds])) : 0;
  });
  const collisions=gearNumbers(49,possible,[],flat.length);
  if (!collisions.length) return axes;
  const keys=new Float64Array(flat.length);
  for (const i of collisions) {
    const group=flat[i], first=group.options[0], key=cappedEquipmentKey(first,engine);
    if (key && group.options.every(o=>o===first ||
        !o.customization && o.candidate===first.candidate && o.variantKey===first.variantKey ||
        cappedEquipmentKey(o,engine)===key)) keys[i]=1+families(key);
  }
  const input:number[]=[];
  let i=0;
  for (const [axis,groups] of axes.entries()) for (const group of groups) {
    input.push(axis,keys[i++],group.options.length);
    for(const o of group.options) input.push(numericField(o.auctionId),numericField(o.candidate.itemId),
      slots(o.candidate.slotType),variants(o.variantKey),numericField(o.quantity),numericField(o.costCopper));
  }
  const result=gearNumbers(50,new Float64Array(input),[],2*flat.length);
  const removed=new Set<AuctionEffectGroup>(), pools=new Map<number,AuctionEffectGroup>();
  for (let j=0;j<result.length;j+=2) {
    const group=flat[result[j]], target=result[j+1];
    if (target>=0) {
      // Preserve physical lots so the joint allocator can still issue receipts.
      for (const offer of group.options) flat[target].options.push(offer);
      removed.add(group);
    } else if (handFamilies) {
      const pool=pools.get(target) ?? {options:[]};
      for (const offer of group.options) pool.options.push(offer);
      pools.set(target,pool);
      handFamilies.set(group,pool);
    }
  }
  return axes.map(groups=>groups.filter(group=>!removed.has(group)));
}

/** Traverse mechanical equipment choices. Allocate purchasable lots jointly for
 * the selected slots so a multi-piece lot can beat the cheapest individual offers. */
export function createAuctionGearEnhancedLoadoutIterator(input: AuctionGearEnhancedLoadoutInput) {
  const slots = parseAuctionGearSlots(input.selectedSlots);
  if (!Array.isArray(input.options) || !Array.isArray(input.loadout) || !input.equipment || typeof input.equipment !== "object" ||
      Array.isArray(input.equipment) || !Number.isSafeInteger(input.specId) || input.specId <= 0) throw new Error("invalid_auction_selection");
  if (!Number.isSafeInteger(input.budgetCopper) || input.budgetCopper < 0) throw new Error("invalid_budget");
  const ids = new Set<string>();
  const options = input.options.slice().sort((a, b) => a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
  for (const option of options) {
    if (typeof option.id !== "string" || !option.id || ids.has(option.id)) throw new Error("invalid_auction_selection");
    ids.add(option.id);
    auctionPlanCost([option]);
  }
  const slotOrder = new Map<string, number>(slots.map((slot, index) => [slot, index]));
  const eligible = options.filter(option => slotOrder.has(option.candidate.slotType) && option.candidate.eligible &&
    option.candidate.compatibility.specId === input.specId && option.candidate.variants.some(variant => variant.key === option.variantKey));
  const resolve = prepareAuctionEquipment(input,eligible,slots);
  const engine = input.engine && ignoresItemContext(input.engine) ? input.engine : undefined;
  const version = input.nativeLotGroups ?? 3;
  if (![1, 2, 3, 4, 5].includes(version)) throw new Error("invalid_search_checkpoint");
  const groupsVersion = engine ? { nativeLotGroups: version } : {};
  const groupVersion = version === 1 || version === 2 ? version : 3;
  const rawGroups = auctionEffectGroups(eligible, slots, option => enhancedGroupKey(option, engine, engine ? groupVersion : undefined));
  const handFamilies = new Map<AuctionEffectGroup, AuctionEffectGroup>();
  const choices = engine && version >= 4
    ? cheaperCappedLots(rawGroups, engine, version === 5 ? handFamilies : undefined) : rawGroups;
  // Zero keeps the equipped item (or the empty slot). It also emits the empty
  // purchase set, allowing the caller to process the retained-equipment case.
  const radices = choices.map(rows => rows.length + 1);
  const domain = gearDomain(radices);
  const total = domain.count;
  const inputKey = createHash("sha256").update(JSON.stringify({ traversal: 3, ...groupsVersion, slots, options, loadout: input.loadout,
    equipment: input.equipment, specId: input.specId, budgetCopper: input.budgetCopper })).digest("hex");
  const initialState = (): AuctionGearEnhancedLoadoutState => ({ version: 2, ...groupsVersion, inputKey, cursor: slots.map(() => 0), exhausted: false, visited: "0" });
  const restore = (saved: AuctionGearEnhancedLoadoutState): AuctionGearEnhancedLoadoutState => {
    if (!saved || saved.version !== 2 || saved.inputKey !== inputKey || !Array.isArray(saved.cursor) || saved.cursor.length !== radices.length ||
        saved.cursor.some((index, slot) => !Number.isSafeInteger(index) || index < 0 || index >= radices[slot]) ||
        typeof saved.exhausted !== "boolean" || typeof saved.visited !== "string" || saved.visited.length > total.length ||
        !/^(0|[1-9]\d*)$/.test(saved.visited)) throw new Error("invalid_search_checkpoint");
    const ordinal = domain.ordinal(saved.cursor);
    if (saved.exhausted ? saved.visited !== total || ordinal !== "0" : saved.visited !== ordinal)
      throw new Error("invalid_search_checkpoint");
    return { version: 2, ...groupsVersion, inputKey, cursor: [...saved.cursor], exhausted: saved.exhausted, visited: saved.visited };
  };
  const advance = (state: AuctionGearEnhancedLoadoutState, axis: number) => {
    if (!nativeTraversal.advance(state.cursor,axis)) state.exhausted = !domain.advance(state.cursor,axis);
  };
  const nativeTraversal = gearTraversal(choices,input.budgetCopper);
  const cheapest = new Map(choices.flat().map((group,i) => [group,nativeTraversal.cheapest[i]]));
  async function procure(groups: AuctionEffectGroup[], signal: AbortSignal) {
    if (groups.every(group => group.options.length === 1)) {
      const options = groups.map(group => group.options[0]);
      try {
        const costCopper = auctionPlanCost(options);
        return costCopper <= input.budgetCopper ? { options, costCopper } : null;
      } catch (error) {
        if (error instanceof Error && error.message === "auction_quantity_exceeded") return null;
        throw error;
      }
    }
    const purchase = await cheapestAuctionEffectSelection(groups, input.budgetCopper, signal);
    purchase?.options.sort((a, b) => slotOrder.get(a.candidate.slotType)! - slotOrder.get(b.candidate.slotType)!);
    return purchase;
  }
  const mainAxis = slotOrder.get("MAIN_HAND") ?? -1, offAxis = slotOrder.get("OFF_HAND") ?? -1;
  // The immutable price snapshot and the verified families are local to
  // this iterator. Armor prefixes can revisit the same pair many times.
  const handPrices = new Map<AuctionEffectGroup | undefined, Map<AuctionEffectGroup | undefined, Float64Array>>();
  let cachedPairs=0;
  function dominatedHandPrice(cursor: number[], paid: AuctionGearOption[]) {
    const main = choices[mainAxis][cursor[mainAxis]-1], off = choices[offAxis][cursor[offAxis]-1];
    const mainFamily = handFamilies.get(main), offFamily = handFamilies.get(off);
    if (!mainFamily && !offFamily) return false;
    const left=mainFamily ?? main, right=offFamily ?? off;
    let alternatives=handPrices.get(left);
    if (!alternatives) handPrices.set(left,alternatives=new Map());
    let costs=alternatives.get(right);
    if (!costs) {
      const inventory:number[]=[];
      const append=(entry?:AuctionEffectGroup)=>{
        for(const o of entry?.options ?? []) inventory.push(o.auctionId,o.costCopper,o.quantity);
      };
      append(left);
      const split=inventory.length;
      append(right);
      costs=gearNumbers(51,new Float64Array(inventory),[split],3);
      // Large hand inventories must never retain their Cartesian product.
      if (cachedPairs===512) {
        handPrices.clear();
        handPrices.set(left,alternatives=new Map());
        cachedPairs=0;
      }
      alternatives.set(right,costs);
      cachedPairs++;
    }
    const a=paid.find(o=>o.candidate.slotType==="MAIN_HAND");
    const b=paid.find(o=>o.candidate.slotType==="OFF_HAND");
    return !!gearNumbers(52,costs,[a?.candidate.itemId ?? 0,b?.candidate.itemId ?? 0,
      a?.auctionId ?? 0,b?.auctionId ?? 0,a?.costCopper ?? 0,b?.costCopper ?? 0,
      mainFamily ? cheapest.get(main)!.costCopper : 0,offFamily ? cheapest.get(off)!.costCopper : 0],1)[0];
  }
  async function nextBatch(saved: AuctionGearEnhancedLoadoutState, limits: AuctionGearEnhancedLoadoutBatchOptions): Promise<AuctionGearEnhancedLoadoutBatch> {
    limits.signal.throwIfAborted();
    if (!Number.isSafeInteger(limits.maxAssignments) || limits.maxAssignments < 1 ||
        !Number.isSafeInteger(limits.maxResults) || limits.maxResults < 1) throw new Error("invalid_search_limit");
    const state = restore(saved), loadouts: AuctionGearEnhancedLoadout[] = [];
    let assignments = 0;
    while (!state.exhausted && assignments < limits.maxAssignments && loadouts.length < limits.maxResults) {
      limits.signal.throwIfAborted();
      if (limits.shouldYield?.()) break;
      const chosen = state.cursor.flatMap((choice, axis) => choice ? [{ group: choices[axis][choice - 1], axis }] : []);
      let advanceAxis = slots.length - 1;
      try {
        const groups = chosen.map(choice => choice.group);
        const decision = nativeTraversal.decision(state.cursor);
        const selectedOffers = decision === -1 ? groups.map(group => cheapest.get(group)!) : undefined;
        const purchase = selectedOffers ? { options: selectedOffers,
          costCopper: nativeTraversal.cost(state.cursor) } :
          decision >= 0 ? null : await procure(groups, limits.signal);
        const higherHandPrice = purchase && handFamilies.size && dominatedHandPrice(state.cursor, purchase.options);
        if (!purchase) {
          // Affordability and supply are monotone: any receipt that satisfies a
          // longer assignment would also satisfy its prefix within budget.
          advanceAxis = decision >= 0 ? decision : chosen.at(-1)!.axis;
          if (decision < 0) for (let length = 1; length < groups.length; length++) {
            if (!await procure(groups.slice(0, length), limits.signal)) {
              advanceAxis = chosen[length - 1].axis;
              break;
            }
          }
        } else if (higherHandPrice) {
          advanceAxis = Math.max(mainAxis, offAxis);
        } else {
          const { options: selected, costCopper: spentCopper } = purchase;
          const { loadout, removedSlots } = resolve(selected);
          loadouts.push({ options: selected, loadout, spentCopper, remainingCopper: input.budgetCopper - spentCopper, removedSlots });
        }
      } catch (error) {
        if (!(error instanceof Error) || !incompatible.has(error.message)) throw error;
        if (["unique_equipped_conflict", "offhand_weapon_not_supported", "two_hand_offhand_conflict"].includes(error.message)) {
          const conflict = auctionConflictingPurchaseSlot(chosen.map(choice => choice.group.options[0]), input.specId);
          if (conflict) advanceAxis = slotOrder.get(conflict)!;
        }
      }
      advance(state, advanceAxis); assignments++;
      if (assignments % 128 === 0) await new Promise<void>(resolve => setImmediate(resolve));
    }
    limits.signal.throwIfAborted();
    state.visited = state.exhausted ? total : domain.ordinal(state.cursor);
    return { state, loadouts, complete: state.exhausted };
  }
  // Completed compatible assignments can be revisited by ordinal without walking
  // the unchanged prefix or materializing the entire equipment domain.
  async function optionIdsAt(ordinal: string, signal: AbortSignal) {
    signal.throwIfAborted();
    const cursor = domain.position(ordinal);
    const groups = choices.flatMap((rows, axis) => {
      const index = cursor[axis];
      return index ? [rows[index - 1]] : [];
    });
    const purchase = await procure(groups, signal);
    if (!purchase) throw new Error("invalid_search_checkpoint");
    return purchase.options.map(option => option.id);
  }
  let singleAliases: Map<string, AuctionGearOption[]> | undefined;
  function equivalentSingles(id: string) {
    singleAliases ??= new Map(choices.flatMap(axis => axis.flatMap(group =>
      group.options.map(option => [option.id, handFamilies.get(group)?.options ?? group.options] as const))));
    return singleAliases.get(id) ?? [];
  }
  return { inputKey, totalAssignments: total, initialState, nextBatch, optionIdsAt, equivalentSingles };
}
