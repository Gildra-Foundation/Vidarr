import { auctionEnhancementRecords } from "./auctionEnhancementCatalog";
import { isDirectRingEnchant, ringGemRepresentative90 } from "./auctionRingRatings";
import { gearNumbers, numericField, symbols } from "./auctionGearCore";
import { candidateLoadoutItem } from "./gearSimulation";
import { ignoresItemContext, supportedAuctionModifiers, validAuctionItemContext } from "./gearItemModifiers";
import type { AuctionEffectGroup } from "./auctionGearEffects";
import type { AuctionGearOption } from "./auctionGearTypes";

const firstRingSlot = "FINGER_1", secondRingSlot = "FINGER_2";
// Every socket bonus on a ring in this native revision. The table check in
// verify-bare-ring-slots.py verifies that each program adds only stats.
const statOnlyRingSocketBonuses = new Set([
  2782, 3153, 3263, 3267, 3308, 3309, 3353, 3354, 3596, 3752, 3765, 4123, 4135, 4143, 4147, 4154,
  4160, 4211, 4827, 4830, 4831, 4833, 4834, 4836, 4837, 4838, 4839, 4840, 5168, 5171, 5199, 5203,
  5207, 5208, 5209, 5210, 5211, 5212, 5214, 5218, 5226, 5234, 5244, 5247, 5248, 5249, 5254, 5265, 5267,
]);

function bareRingIdentity(option: AuctionGearOption, engine: string) {
  const candidate = option.candidate;
  const variant = candidate.variants.find(row => row.key === option.variantKey);
  const resolution = variant?.resolution;
  const enhancements = resolution?.enhancements;
  if (!Number.isSafeInteger(option.auctionId) || option.auctionId <= 0 ||
      !Number.isSafeInteger(option.quantity) || option.quantity < 1 ||
      !Number.isSafeInteger(option.costCopper) || option.costCopper <= 0 ||
      option.id !== `${option.auctionId}:${candidate.slotType}:${option.variantKey}`) return;
  if (option.customization || !candidate.constraints || candidate.constraints.setId || candidate.constraints.setName) return;
  if (!variant || !Number.isInteger(variant.itemLevel) || variant.itemLevel <= 0 ||
      !validAuctionItemContext(variant.contextId) || !supportedAuctionModifiers(variant.modifiers ?? []) ||
      !Array.isArray(variant.bonusIds) || variant.bonusIds.length > 20 || !variant.bonusIds.every((id, i, bonuses) =>
        Number.isInteger(id) && id > 0 && id <= 1_000_000 && (!i || id > bonuses[i - 1]))) return;
  if (!resolution || resolution.engine !== engine ||
      resolution.metadataVersion !== 3 || resolution.weapon || resolution.effects?.length ||
      !Array.isArray(resolution.appliedStatsV1) || resolution.appliedStatsV1.length !== 46 ||
      !resolution.appliedStatsV1.every(Number.isSafeInteger)) return;
  // Local replacements receive gems only through customization, excluded above.
  // The native loader can populate socket_bonus_stats before checking colors.
  // Any such stats travel with their original item when both rings swap.
  if (enhancements?.status !== "verified" || !Array.isArray(enhancements.socketColors) ||
    enhancements.socketColors.length !== 3) return;
  const constraints = Object.entries(candidateLoadoutItem(candidate)).filter(([key]) => key !== "slotType").sort(([a], [b]) => a.localeCompare(b));
  const key = JSON.stringify([option.variantKey, variant.itemLevel, variant.contextId, variant.bonusIds, variant.modifiers, constraints,
    resolution.appliedStatsV1, enhancements.socketColors, enhancements.socketBonusId, option.quantity, option.costCopper]);
  return {key,fields:[candidate.itemId,candidate.inventoryType,candidate.itemClassId,candidate.itemSubclassId,
    Number(resolution.nativeNoItemEffects===true || resolution.nativeIgnoredRingUseV1===true),
    Number(!variant.bonusIds.length && (variant.modifiers ?? []).every(modifier=>modifier.type===28)),
    Number(Array.isArray(resolution.effects) && !resolution.effects.length),
    enhancements.socketCount,enhancements.socketBonusId,Number(statOnlyRingSocketBonuses.has(enhancements.socketBonusId ?? -1)),
    enhancements.requiredProfessionId,...enhancements.socketColors].map(x=>numericField(x as number))};
}

/** Two bare local rings give the pinned Fury actor the same integer stat sum and
 * average level in either orientation. Neither registers an effect, gem or set
 * bonus. Keep the physical receipt preferred by observeAuctionEquipment.
 * A proof only spans other slots when neither can consume the selected lots. */
export function auctionRingMirrorOrder(groups: AuctionEffectGroup[][], slots: string[], engine: string, specId: number) {
  if (specId !== 72) return;
  return ringOrder(groups, slots, engine, specId);
}

function ringOrder(groups: AuctionEffectGroup[][], slots: string[], engine: string, specId: number) {
  const left = slots.indexOf(firstRingSlot), right = slots.indexOf(secondRingSlot);
  if (!ignoresItemContext(engine) || left < 0 || right <= left) return;
  const shared: number[] = [];
  for (const [i,axis] of groups.entries()) if (i!==left && i!==right)
    for (const group of axis) for (const option of group.options) shared.push(numericField(option.auctionId));
  const rows:number[] = [];
  const identity = symbols<string>();
  const write = (axis: number) => {
    for (const group of groups[axis]) {
      rows.push(group.options.length);
      for (const option of group.options) {
        const ring=bareRingIdentity(option,engine);
        rows.push(numericField(option.auctionId),numericField(option.costCopper));
        if (ring) rows.push(1+identity(ring.key),...ring.fields);
        else rows.push(...Array(15).fill(0));
      }
    }
  };
  write(left);
  const split=rows.length;
  write(right);
  const pairs=gearNumbers(47,new Float64Array(rows),[specId,Number(ignoresItemContext(engine)),split,...shared],
    3*Math.min(groups[left].length,groups[right].length));
  if (!pairs.length) return;
  const leftRank: number[]=[],rightRank: number[]=[], byLot=new Map<number,number>();
  for (let i=0;i<pairs.length;i+=3) {
    leftRank[pairs[i]]=rightRank[pairs[i+1]]=i+1;
    byLot.set(pairs[i+2],i+1);
  }
  const empty=new Float64Array(0);
  const skip=(a?:number,b?:number)=>!!(a && b && gearNumbers(48,empty,[a,b],1)[0]);
  return {
    left,axis:right,leftRank,rightRank,
    skips(cursor:number[]) { return skip(leftRank[cursor[left]],rightRank[cursor[right]]); },
    skipsReceipt(options:AuctionGearOption[]) {
      const a=options.find(o=>o.candidate.slotType===firstRingSlot);
      const b=options.find(o=>o.candidate.slotType===secondRingSlot);
      return skip(a && byLot.get(a.auctionId),b && byLot.get(b.auctionId));
    },
  };
}

const supplyEffects = new Map(auctionEnhancementRecords.map(r =>
  [r.kind + ":" + r.consumableItemId, r.simulationId]));

// Both the screen and the remeasured finalists can contain swapped receipts.
// Only infer single-slot equivalence with a complete view of worn equipment.
export function marketRingIdentity(context: import("./auctionGearRunner").AuctionGearContext,
  options: ReadonlyMap<string,AuctionGearOption>, engine: string) {
  if (context.input.combatPolicy || ![72,251].includes(context.specId)) return;
  const empty = !!context.currentBySlot && !!context.loadout && [firstRingSlot,secondRingSlot].every(slot =>
    !context.currentBySlot.has(slot) && !context.loadout.some(item => item.slotType === slot));
  return ringPurchaseIdentity(options,engine,context.specId,empty,context.character.level);
}

// A shortlist can receive both orientations on different pages. Reuse the
// native proof for the actual purchased lots, without materializing either axis.
export function ringPurchaseIdentity(
  options: ReadonlyMap<string,AuctionGearOption>, engine: string, specId: number, bothEmpty: boolean, level?: number,
) {
  if ((specId !== 72 && !(specId === 251 && level === 90)) || !ignoresItemContext(engine)) return;
  const slots = [firstRingSlot, secondRingSlot];
  const certified = new WeakMap<AuctionGearOption,boolean>();
  function verified(o: AuctionGearOption) {
    const known = certified.get(o);
    if (known !== undefined) return known;
    const pair = slots.map(slot => options.get([o.auctionId,slot,o.variantKey].join(":")));
    const ok = pair.includes(o) && pair.every((item,i) => item?.candidate.slotType === slots[i]) &&
      !!ringOrder(pair.map(item => [{options:[item!]}]),slots,engine,specId);
    certified.set(o,ok);
    return ok;
  }
  return (row: import("./auctionGearEnhancementStage").AuctionEnhancedRecommendation) => {
    const c = row.configuration;
    if (row.simulation.engine !== engine || row.simulation.simcModelWarningV1 || row.removedSlots?.length || c.ownedChanges?.length ||
        (c.slots.length !== 2 && !(bothEmpty && c.slots.length === 1)) ||
        row.optionIds.length !== c.slots.length) return;
    const selected = row.optionIds.map(id => options.get(id));
    const seen = new Set<string>();
    const lots: string[] = [];
    const effects: string[] = [];
    for (const edit of c.slots) {
      if (!slots.includes(edit.slotType) || seen.has(edit.slotType)) return;
      seen.add(edit.slotType);
      const option = selected.find(o => o?.candidate.slotType === edit.slotType);
      if (!option || option.variantKey !== edit.variantKey || !verified(option)) return;
      const enhanced = !!edit.enchantId || edit.gemIds.some(Boolean);
      if (enhanced || specId === 251) {
        const variant = option.candidate.variants.find(v => v.key === option.variantKey);
        const host = variant?.resolution, sockets = host?.enhancements;
        if (level !== 90 || !variant || host?.nativeNoItemEffects !== true ||
            sockets?.status !== "verified" || sockets.socketBonusId !== 0 ||
            edit.gemIds.length !== sockets.socketCount) return;
        // Only direct integer ratings travel with the exact same host.
        // Leave conditional effects and unverified spell drivers separate.
        if (edit.enchantId && (variant.itemLevel < 120 || !isDirectRingEnchant(edit.enchantId))) return;
        if (edit.gemIds.some(id => id && (variant.itemLevel < 10 || ringGemRepresentative90(id) === undefined))) return;
      }
      if (edit.enchantId) effects.push("enchant:" + edit.enchantId);
      for (const id of edit.gemIds) if (id) effects.push("gem:" + id);
      lots.push(JSON.stringify([option.auctionId,option.variantKey,edit.enchantId,edit.gemIds]));
    }
    if (effects.length || c.consumables.length) {
      let cost = c.itemsCopper;
      for (const x of c.consumables) {
        const id = supplyEffects.get(x.kind + ":" + x.itemId);
        if (!id || !Number.isSafeInteger(x.quantity) || x.quantity <= 0 || x.quantity > effects.length ||
            x.missingQuantity !== 0 || x.quotedCopper === null || x.quotedCopper <= 0) return;
        cost += x.quotedCopper;
        for (let n = 0; n < x.quantity; n++) {
          const i = effects.indexOf(x.kind + ":" + id);
          if (i < 0) return;
          effects.splice(i,1);
        }
      }
      if (effects.length || cost !== c.totalCopper) return;
    }
    if (!c.consumables.length && specId === 72) return JSON.stringify(lots.sort());
    const {iterations,dps,dpsError} = row.simulation;
    if (!Number.isSafeInteger(iterations) || iterations <= 0 || !Number.isFinite(dps) || !Number.isFinite(dpsError) || (dpsError ?? -1) < 0) return;
    const supplies = c.consumables.map(x => JSON.stringify([x.kind,x.itemId,x.quantity])).sort();
    return JSON.stringify([lots.sort(),supplies,iterations,dps,dpsError]);
  };
}
