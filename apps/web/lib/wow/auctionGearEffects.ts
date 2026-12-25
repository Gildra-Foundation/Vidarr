import { gearNumbers, numericField, symbols } from "./auctionGearCore";
import { createHash } from "node:crypto";
import { auctionMeasurementContract, candidateLoadoutItem } from "./gearSimulation";
import type { GearLoadoutItem } from "./gearCompatibility";
import { auctionMissiveComparison, auctionNativeItemOptions, ignoresItemContext, supportedAuctionModifiers, validAuctionItemContext, verifiedAuctionDropCurve } from "./gearItemModifiers";
import type { AuctionGearOption } from "./auctionGearTypes";

/** Native input identity: auction price/lot identity does not change item effects. */
export function auctionSelectionEffectKey(options: AuctionGearOption[], engine?: string, craftedSymmetry: boolean | "missive" = false, groupUnusedScaling: boolean | "tuning-cap" | "drop-curve" = false) {
  return createHash("sha256").update(JSON.stringify(options.map(option => {
    const variant = option.candidate.variants.find(v => v.key === option.variantKey);
    if (!variant) throw new Error("simulation_variant_not_found");
    const bare = groupUnusedScaling && !option.customization && variant.bonusIds?.length === 0;
    const resolution = engine && variant.resolution?.engine === engine ? variant.resolution : undefined;
    const curve = groupUnusedScaling === "drop-curve" ? resolution?.nativeDropCurveV1 : undefined;
    const tuning = typeof groupUnusedScaling === "string" && resolution
      ? resolution.nativeContentTuningV1 : undefined;
    const missive = engine && craftedSymmetry === "missive" && !option.customization
      ? auctionMissiveComparison(variant, option.candidate.slotType, engine) : undefined;
    const source = missive ? { ...variant, ...missive } : variant;
    const item = engine ? auctionNativeItemOptions(source, engine, bare, tuning, curve) : source;
    const cap = "dropCurveLevel" in item && item.dropCurveLevel !== undefined ? ["drop-curve-v1", item.dropCurveLevel] :
      "contentTuningCap" in item ? [item.contentTuningCap] : [];
    let modifiers = [...(item.modifiers ?? [])].sort((a, b) => a.type - b.type || a.value - b.value);
    // Keep certified groups separate from historical and uncertified offers,
    // even when the latter already use ascending crafting modifier values.
    const symmetric = craftedSymmetry && !option.customization && engine && ignoresItemContext(engine) &&
      variant.resolution?.engine === engine && variant.resolution.nativeCraftedSymmetryV1 === true &&
      validAuctionItemContext(variant.contextId) && supportedAuctionModifiers(modifiers);
    if (symmetric) {
      const first = modifiers.find(m => m.type === 29), second = modifiers.find(m => m.type === 30);
      if (first && second && first.value !== second.value) {
        modifiers = modifiers.map(m => m === first ? { ...m, value: Math.min(first.value, second.value) } :
          m === second ? { ...m, value: Math.max(first.value, second.value) } : m);
        return [option.candidate.slotType, option.candidate.itemId, variant.bonusIds, item.contextId ?? 0, modifiers, "crafted-symmetry-v1", ...cap];
      }
    }
    return [option.candidate.slotType, option.candidate.itemId, source.bonusIds,
      item.contextId ?? 0, modifiers, ...cap,
      ...(option.customization ? [{ enchantId: option.customization.enchantId ?? 0, gemIds: option.customization.gemIds ?? [] }] : [])];
  }).sort((a, b) => String(a[0]).localeCompare(String(b[0]))))).digest("hex");
}

const plainArmorSlots: ReadonlySet<string> = new Set(["HEAD", "SHOULDER", "BACK", "CHEST", "WRIST", "HANDS", "WAIST", "LEGS", "FEET"]);

/** A missive consumes both crafting placeholders before SimC reads the selected
 * secondary stats. Preserve the inventory slot, item, ordered bonuses and every
 * other native input. The original variant is still used to buy and equip it. */
export function armorMissiveInputs(option: AuctionGearOption, engine: string) {
  const c = option.candidate;
  if (c.itemClassId !== 4 || !plainArmorSlots.has(c.slotType)) return;
  const v = c.variants.find(row => row.key === option.variantKey), r = v?.resolution;
  if (!v?.bonusIds?.some(id => id >= 8790 && id <= 8795) || r?.engine !== engine || r.metadataVersion !== 3 || r.nativeNoItemEffects !== true ||
      r.weapon || r.effects?.length || r.enhancements?.status !== "verified" ||
      !Number.isSafeInteger(v.itemLevel) || v.itemLevel <= 0 ||
      r.appliedStatsV1?.length !== 46 || !r.appliedStatsV1.every(Number.isSafeInteger)) return;
  const missive = auctionMissiveComparison(v, c.slotType, engine, true);
  if (missive) return { missive, stats: r.appliedStatsV1, level: v.itemLevel };
}

// Pinned chest enchants with only STAT and RESISTANCE operations. SimC
// adds their contribution to the player's stats without rereading the item's
// unrounded rating allocations. The enchant ID remains part of the score key.
const directChestEnchants = new Set([
  15, 16, 17, 18, 24, 41, 242, 246, 254, 843, 850, 857,
  908, 913, 1843, 1893, 1953, 2381, 2503, 2659, 2792, 2793, 2794, 2841,
  2933, 3150, 3233, 3236, 3245, 3297, 3329, 3330, 4070, 4077, 4088, 4103,
  4120, 4121, 4417, 4418, 4420, 4869, 5237, 5260, 6614, 6615, 6616, 6620,
  6621, 6622, 6623, 6624, 6625,
]);

/** A certified substitution must preserve the item identity observable to APLs
 * and the ordered bonus IDs observable to other equipped items' effects. */
export function auctionAppliedStatsKey(options: AuctionGearOption[], engine: string, proofMode: boolean | "enchanted-suffix" = false): string | undefined {
  const pieces: Array<[string, unknown]> = [];
  let certified = false;
  let enchantedSuffix = false;
  const pinned = ignoresItemContext(engine);
  for (const option of options) {
    const enchant = option.customization?.enchantId;
    if (option.customization && (proofMode !== "enchanted-suffix" ||
        option.candidate.slotType !== "CHEST" || !enchant || !directChestEnchants.has(enchant) ||
        option.customization.gemIds?.length)) return;
    const c = option.candidate, t = c.constraints;
    const v = c.variants.find(row => row.key === option.variantKey), r = v?.resolution;
    if (!v || !validAuctionItemContext(v.contextId)) return;
    const e = r?.enhancements, stats = r?.appliedStatsV1;
    // This pinned waist program has two alternatives. 13695 adds one
    // prismatic socket, 13696 does nothing. Neither contributes a combat
    // effect or a cross-item description tag. Without a gem or socket bonus
    // their native stat vectors and all other inputs must still match.
    const emptySocket = proofMode === true && pinned && c.slotType === "WAIST" && c.inventoryType === 6 &&
      v.bonusIds.length === 4 && v.bonusIds[0] === 6652 && v.bonusIds[1] === 13663 && v.bonusIds[3] === 13901 &&
      e?.status === "verified" && e.socketColors?.length === 3 && e.socketColors[1] === 0 && e.socketColors[2] === 0 &&
      ((v.bonusIds[2] === 13695 && e.socketCount === 1 && e.socketColors[0] === 14) ||
       (v.bonusIds[2] === 13696 && e.socketCount === 0 && e.socketColors[0] === 0));
    if (plainArmorSlots.has(c.slotType) && c.itemClassId === 4 && Number.isSafeInteger(v.itemLevel) && v.itemLevel > 0 &&
        r?.engine === engine && r.nativeNoItemEffects === true && !r.effects?.length && !r.weapon &&
        !t.setId && !t.setName && !t.crafted && !t.uniqueEquipped && !t.limitCategoryId &&
        e?.status === "verified" && (e.socketCount === 0 || emptySocket) && e.socketBonusId === 0 && e.requiredProfessionId === 0 &&
        stats?.length === 46 && stats.every(Number.isSafeInteger) && supportedAuctionModifiers(v.modifiers ?? [])) {
      // The worker never emits reagent IDs (38–51). Drop level and content
      // tuning can be ignored only with positive evidence from the native resolver.
      const scaling = r.nativeScalingInputsV1;
      const certifiedScaling = !emptySocket && pinned && scaling?.length === 4 &&
        scaling.every(value => Number.isSafeInteger(value) && value >= 0 && value <= 2147483647);
      // A legacy stat suffix can carry a different list ID for the exact same
      // ordered DBC operations. Every other bonus keeps its original identity.
      const suffix = r.nativeSuffixProgramV1;
      const verifiedSuffix = certifiedScaling && v.bonusIds.length === 1 && Number.isSafeInteger(v.bonusIds[0]) &&
        v.bonusIds[0] >= 1 && v.bonusIds[0] <= 500 && typeof suffix === "string" && /^[a-f0-9]{64}$/.test(suffix);
      let bonuses: string | number[] = emptySocket ? "empty-waist-socket-v1" : v.bonusIds;
      let appliedEnchant: number | undefined;
      if (verifiedSuffix) {
        // On this DBC the certified two-allocation suffixes below 251 only
        // add secondary ratings. Bare combat consumes their final integer
        // ratings via item_t::total_stats. Direct chest enchants only append
        // their own stats. Both items must carry the same enchant.
        const ratingsOnly = (proofMode === true || !!enchant) && v.bonusIds[0] <= 250 &&
          scaling.every(value => value === 0) && (v.modifiers ?? []).every(m => m.type === 28);
        bonuses = ratingsOnly ? "bare-secondary-suffix-v1" : suffix;
        if (ratingsOnly && enchant) {
          appliedEnchant = enchant;
          enchantedSuffix = true;
        }
      }
      if (option.customization && !appliedEnchant) return;
      const modifiers = (v.modifiers ?? []).filter(m => (m.type < 38 || m.type > 51) &&
        !(certifiedScaling && (m.type === 9 || m.type === 28))).sort((a, b) => a.type - b.type);
      pieces.push([c.slotType, [c.itemId, c.inventoryType, c.itemSubclassId, v.itemLevel, bonuses,
        pinned ? 0 : v.contextId ?? 0, modifiers, certifiedScaling ? scaling : null, stats, ...(appliedEnchant ? [appliedEnchant] : [])]]);
      certified = true;
    } else {
      if (option.customization) return;
      pieces.push([c.slotType, [auctionSelectionEffectKey([option]), v.bonusIds]]);
    }
  }
  if (!certified || (proofMode === "enchanted-suffix" && !enchantedSuffix)) return;
  pieces.sort(([a], [b]) => a.localeCompare(b));
  return "applied-v2:" + createHash("sha256").update(JSON.stringify([auctionMeasurementContract, engine, pieces])).digest("hex");
}

/** For prefix-free IDs, inserting the same purchases preserves the order of
 * the sorted, pipe-separated receipt used by the public tie-breaker. */
export function stableAuctionReceiptOrder(options: AuctionGearOption[]) {
  return !!receiptOrder(options)[0];
}

export function receiptOrder(options: AuctionGearOption[]) {
  const size=options.reduce((n,o)=>n+1+o.id.length,0);
  const rows=new Float64Array(size);
  let p=0;
  for (const {id} of options) {
    rows[p++]=id.length;
    for (let j=0;j<id.length;j++) rows[p++]=id.charCodeAt(j);
  }
  return gearNumbers(44,rows,[],options.length+1);
}

/** For every marked offer any legal completion can buy the cheaper equivalent
 * in the same slot. A shared lot or item identity could invalidate that receipt. */
export function auctionDominatedArmorOptions(options: AuctionGearOption[], loadout: GearLoadoutItem[],
  specId: number, engine: string, bareEquipmentProofs = false, replacements?: Map<string,string>,
  order = receiptOrder(options)): Set<string> {
  const slots=symbols<string>(), items=symbols<number>(), lots=symbols<number>(), effects=symbols<string>();
  const worn=[specId];
  for (const item of loadout) worn.push(slots(item.slotType),items(item.itemId));
  const rows=new Float64Array(options.length*5);
  let p=0;
  for (const {candidate,auctionId} of options) {
    rows[p++]=slots(candidate.slotType);
    rows[p++]=items(candidate.itemId);
    rows[p++]=lots(auctionId);
    rows[p++]=numericField(candidate.compatibility?.specId);
    rows[p++]=Number(!!candidate.eligible);
  }
  const eligible = gearNumbers(45,rows,worn,options.length);
  const keyed:number[]=[];
  for (const i of eligible) {
    const option=options[i], candidate=option.candidate;
    const keys = new Set([auctionAppliedStatsKey([option], engine)]);
    if (bareEquipmentProofs && (candidate.slotType === "WAIST" ||
        candidate.variants.some(v => v.key === option.variantKey && v.resolution?.nativeSuffixProgramV1)))
      keys.add(auctionAppliedStatsKey([option], engine, true));
    for (const key of keys) if(key) keyed.push(i,effects(key),option.costCopper,order[1+i]);
  }
  const pairs=gearNumbers(46,new Float64Array(keyed),[order[0]],keyed.length/2);
  const dominated=new Set<string>();
  for (let i=0;i<pairs.length;i+=2) {
    const id=options[pairs[i]].id;
    dominated.add(id);
    replacements?.set(id,options[pairs[i+1]].id);
  }
  return dominated;
}

export type AuctionEffectGroup = { options: AuctionGearOption[] };

// Inclusive bonus-list ranges with the same native suffix name. Each member
// adds only two secondary ratings. verify-rating-suffixes.py checks all rows.
const jewelrySuffixRanges = [
  [19, 39, 13150], [45, 86, 13151], [87, 107, 13152], [108, 128, 13156],
  [129, 149, 13150], [150, 170, 13157], [175, 195, 13156], [196, 216, 13161],
  [217, 237, 13157], [238, 250, 13152], [1676, 1682, 13152], [1683, 1689, 13151],
  [1690, 1696, 13150], [1697, 1703, 13156], [1704, 1710, 13157], [1711, 1717, 13161],
] as const;

/** Bare local jewelry contributes the final integer ratings. Retain the
 * item ID, level and suffix name that other equipment and APLs can observe.
 * Legacy assembly cursors must reproduce their original ring group keys. */
export function bareJewelrySuffixIdentity(option: AuctionGearOption, engine: string, legacyRings = false) {
  const c = option.candidate;
  const ring = c.slotType === "FINGER_1" || c.slotType === "FINGER_2";
  const neck = !legacyRings && c.slotType === "NECK" && c.itemId !== 158075;
  if (option.customization || !(ring && c.inventoryType === 11 || neck && c.inventoryType === 2) ||
      c.itemClassId !== 4 || c.itemSubclassId !== 0 || !c.constraints || c.constraints.crafted ||
      c.constraints.setId || c.constraints.setName || !ignoresItemContext(engine)) return;
  const v = c.variants.find(row => row.key === option.variantKey);
  if (!v || !Array.isArray(v.bonusIds) || v.bonusIds.length !== 1 || !Number.isSafeInteger(v.bonusIds[0]) ||
      !Number.isSafeInteger(v.itemLevel) || v.itemLevel <= 0 || !validAuctionItemContext(v.contextId) ||
      !supportedAuctionModifiers(v.modifiers ?? []) || v.modifiers?.some(m => m.type !== 28)) return;
  const id = v.bonusIds[0];
  if (legacyRings && id !== 1679 && id !== 1680) return;
  const family = jewelrySuffixRanges.find(([first, last]) => first <= id && id <= last);
  if (!family) return;
  const r = v.resolution, e = r?.enhancements;
  if (!r || r.engine !== engine || r.metadataVersion !== 3 || r.nativeNoItemEffects !== true || r.weapon || r.effects?.length ||
      r.nativeScalingInputsV1?.length !== 4 || !r.nativeScalingInputsV1.every(value => value === 0) ||
      e?.status !== "verified" || e.socketCount !== 0 || e.socketBonusId !== 0 || e.requiredProfessionId !== 0 ||
      e.socketColors?.length !== 3 || !e.socketColors.every(value => value === 0) ||
      r.appliedStatsV1?.length !== 46 || !r.appliedStatsV1.every(Number.isSafeInteger)) return;
  if (legacyRings) return ["bare-ring-suffix-13152", c.itemId, v.itemLevel, v.contextId ?? 0, v.modifiers ?? [], r.appliedStatsV1];
  if (id <= 250 && (typeof r.nativeSuffixProgramV1 !== "string" || !/^[a-f0-9]{64}$/.test(r.nativeSuffixProgramV1))) return;
  return ["bare-jewelry-suffix-v1", family[2], c.itemId, v.itemLevel, v.modifiers ?? [], r.appliedStatsV1];
}

/** 13668 adds the same prismatic socket to either ring. The other list
 * has exactly one level-setting operation and two ignored operations in
 * pinned SimC. The native certificate binds its output to this lot's drop
 * level and tuning. The caller must compare any installed gem and enchant. */
export function auctionSocketedRingCurve(option: AuctionGearOption, engine: string) {
  const c = option.candidate;
  if ((c.slotType !== "FINGER_1" && c.slotType !== "FINGER_2") || c.inventoryType !== 11 ||
      c.itemClassId !== 4 || c.itemSubclassId !== 0 || c.constraints.crafted || c.constraints.setId ||
      c.constraints.setName || !ignoresItemContext(engine)) return;
  const v = c.variants.find(row => row.key === option.variantKey), r = v?.resolution, e = r?.enhancements;
  if (!v || !Array.isArray(v.bonusIds) || v.bonusIds.length !== 2 || v.bonusIds[0] !== 13668 || (v.bonusIds[1] !== 13729 && v.bonusIds[1] !== 13900) ||
      !Number.isSafeInteger(v.itemLevel) || v.itemLevel <= 0 || !validAuctionItemContext(v.contextId) ||
      !supportedAuctionModifiers(v.modifiers ?? []) || v.modifiers?.some(m => m.type !== 9 && m.type !== 28) ||
      verifiedAuctionDropCurve(v.modifiers ?? [], r?.nativeDropCurveV1) !== v.itemLevel) return;
  if (!r || r.engine !== engine || r.metadataVersion !== 3 || r.nativeNoItemEffects !== true || r.weapon || r.effects?.length ||
      e?.status !== "verified" || e.socketCount !== 1 || e.socketBonusId !== 0 || e.requiredProfessionId !== 0 ||
      e.socketColors?.length !== 3 || e.socketColors[0] !== 14 || e.socketColors[1] !== 0 || e.socketColors[2] !== 0 ||
      r.appliedStatsV1?.length !== 46 || !r.appliedStatsV1.every(Number.isSafeInteger)) return;
  return ["socketed-ring-curve-v1", c.itemId, v.itemLevel, r.appliedStatsV1];
}

/** The native curve certificate verifies the raw item level written by the
 * one scaling operation. In 18428cd lists 13729 and 13900 only perform that
 * write. 13730 also writes quality, so retain that ordered program separately.
 * Weapon type, original item ID, level and quality fix the native damage table.
 * The display damage fields alone would lose unrounded weapon DPS. */
export function bareWeaponCurveIdentity(option: AuctionGearOption, engine: string) {
  const c = option.candidate, t = c.constraints;
  if (!ignoresItemContext(engine) || option.customization || c.itemClassId !== 2 ||
      (c.slotType !== "MAIN_HAND" && c.slotType !== "OFF_HAND") ||
      t.crafted || t.setId || t.setName) return;
  const v = c.variants.find(row => row.key === option.variantKey), r = v?.resolution;
  const e = r?.enhancements, w = r?.weapon;
  if (!v || !validAuctionItemContext(v.contextId) || !Number.isSafeInteger(v.itemLevel) || v.itemLevel <= 0 ||
      !supportedAuctionModifiers(v.modifiers ?? []) || v.modifiers?.some(m => m.type !== 9 && m.type !== 28) ||
      !r || r.engine !== engine || r.metadataVersion !== 3 || r.nativeNoItemEffects !== true || r.effects?.length ||
      verifiedAuctionDropCurve(v.modifiers ?? [], r.nativeWeaponCurveV1) !== v.itemLevel ||
      e?.status !== "verified" || e.socketCount !== 0 || e.socketColors?.length !== 3 || e.socketColors.some(Boolean) ||
      e.socketBonusId !== 0 || e.requiredProfessionId !== 0 || !w ||
      ![w.minDamage, w.maxDamage, w.dps, w.speedSeconds].every(Number.isFinite) ||
      (w.combatDps !== undefined && (!Number.isFinite(w.combatDps) || w.combatDps <= 0)) ||
      w.minDamage < 0 || w.maxDamage <= 0 || w.maxDamage < w.minDamage || w.dps <= 0 || w.speedSeconds <= 0 ||
      r.appliedStatsV1?.length !== 46 || !r.appliedStatsV1.every(Number.isSafeInteger)) return;
  const b = v.bonusIds;
  const curveOnly = b?.length === 1 && (b[0] === 13729 || b[0] === 13900);
  if (!curveOnly && !(b?.length === 2 && b[0] === 6652 && b[1] === 13730)) return;
  return ["bare-weapon-curve-v1", c.itemId, c.inventoryType, c.itemSubclassId, v.itemLevel, curveOnly ? 0 : 13730,
    w.minDamage, w.maxDamage, w.dps, w.speedSeconds, w.combatDps ?? null, r.appliedStatsV1];
}

/** On these socketless programs the first list is either a no-op (6652)
 * or indestructibility (43). The latter's stat 64 translates to STAT_NONE
 * and its type-9 repair operation is ignored. Neither adds an observable
 * suffix or description. Keep every subsequent list and native input. */
export function indestructibleItemIdentity(option: AuctionGearOption, engine: string) {
  const c = option.candidate;
  const hand = c.itemClassId === 2 && (c.slotType === "MAIN_HAND" || c.slotType === "OFF_HAND");
  if (!hand && !(c.itemClassId === 4 && plainArmorSlots.has(c.slotType))) return;
  const v = c.variants.find(row => row.key === option.variantKey), b = v?.bonusIds;
  if (!v || !b || (b[0] !== 43 && b[0] !== 6652)) return;
  const program = hand ? b.length === 2 && (b[1] === 12769 || b[1] === 13901)
    : b.length === 3 && b[1] === 12817 && b[2] === 13663;
  const r = v.resolution, e = r?.enhancements, weapon = r?.weapon;
  if (!program || !ignoresItemContext(engine) || !validAuctionItemContext(v.contextId) ||
      !Number.isSafeInteger(v.itemLevel) || v.itemLevel <= 0 || !supportedAuctionModifiers(v.modifiers ?? []) ||
      v.modifiers?.some(m => m.type !== 9 && m.type !== 28) || r?.engine !== engine || r.metadataVersion !== 3 ||
      r.nativeNoItemEffects !== true || r.effects?.length || c.constraints.crafted || c.constraints.setId || c.constraints.setName ||
      e?.status !== "verified" || e.socketCount !== 0 || e.socketBonusId !== 0 || e.requiredProfessionId !== 0 ||
      e.socketColors?.length !== 3 || e.socketColors.some(color => color !== 0) ||
      r.appliedStatsV1?.length !== 46 || !r.appliedStatsV1.every(Number.isSafeInteger)) return;
  if (hand ? !weapon || ![weapon.minDamage, weapon.maxDamage, weapon.dps, weapon.speedSeconds].every(Number.isFinite) ||
      (weapon.combatDps !== undefined && (!Number.isFinite(weapon.combatDps) || weapon.combatDps <= 0)) ||
      weapon.minDamage < 0 || weapon.maxDamage < weapon.minDamage || weapon.dps <= 0 || weapon.speedSeconds <= 0 : !!weapon) return;
  return ["indestructible-v1", c.itemId, c.inventoryType, c.itemSubclassId, b.slice(1), v.itemLevel,
    auctionNativeItemOptions(v, engine, false, r.nativeContentTuningV1), r.appliedStatsV1, weapon] as const;
}

/** At the pinned revision a positive certificate identifies a single type-51 level
 * write plus constant operations. The two verified programs below reach the same
 * native state when their resolved level matches. Other programs keep their list. */
export function bareArmorConstantCurveIdentity(option: AuctionGearOption, engine: string, equivalentPrograms = false) {
  const c = option.candidate, t = c.constraints;
  if (!ignoresItemContext(engine) || option.customization || c.itemClassId !== 4 || !plainArmorSlots.has(c.slotType) ||
      t.crafted || t.setId || t.setName || t.uniqueEquipped || t.limitCategoryId) return;
  const v = c.variants.find(row => row.key === option.variantKey), r = v?.resolution, e = r?.enhancements;
  if (!v || !Number.isSafeInteger(v.itemLevel) || v.itemLevel <= 0 || !validAuctionItemContext(v.contextId) ||
      !v.bonusIds?.length || !supportedAuctionModifiers(v.modifiers ?? []) ||
      v.modifiers?.some(m => m.type !== 9 && m.type !== 28) ||
      r?.engine !== engine || r.metadataVersion !== 3 || r.nativeNoItemEffects !== true || r.weapon || r.effects?.length ||
      e?.status !== "verified" || e.socketCount !== 0 || e.socketColors?.length !== 3 || e.socketColors.some(Boolean) ||
      e.socketBonusId !== 0 || e.requiredProfessionId !== 0 ||
      verifiedAuctionDropCurve(v.modifiers ?? [], r.nativeArmorCurveV1) !== v.itemLevel ||
      r.appliedStatsV1?.length !== 46 || !r.appliedStatsV1.every(Number.isSafeInteger)) return;
  // 13578/13663 perform no operation. 13729/13900 each write only the
  // certified level and Midnight scaling flag. Neither list adds an equip
  // effect, changes quality, supplies a suffix or carries a description tag.
  const [first, second] = v.bonusIds;
  const equivalent = equivalentPrograms && v.bonusIds.length === 2 && r.effects?.length === 0 &&
    ((first === 13578 && second === 13729) || (first === 13663 && second === 13900));
  if (equivalent) return ["bare-armor-resolved-curve-v1", c.itemId, c.inventoryType, c.itemSubclassId,
    v.itemLevel, r.appliedStatsV1] as const;
  return ["bare-armor-constant-curve-v1", c.itemId, c.inventoryType, c.itemSubclassId,
    v.bonusIds, v.itemLevel, r.appliedStatsV1] as const;
}

export function auctionEffectGroupKey(option: AuctionGearOption, engine?: string, craftedSymmetry: boolean | "missive" = false, groupUnusedScaling: boolean | "tuning-cap" | "drop-curve" = false, bareJewelry: boolean | "socket-curve" | "jewelry-suffix" = false, bareWeapon = false, bareArmorConstant: boolean | "equivalent-curves" | "curves-and-missives" = false, groupIndestructible = false) {
  const constraints = Object.entries(candidateLoadoutItem(option.candidate))
    .filter(([, value]) => value !== undefined).sort(([a], [b]) => a.localeCompare(b));
  const suffix = bareJewelry && engine ? bareJewelrySuffixIdentity(option, engine, bareJewelry !== "jewelry-suffix") : undefined;
  const curve = typeof bareJewelry === "string" && !option.customization && engine ? auctionSocketedRingCurve(option, engine) : undefined;
  const weapon = bareWeapon && engine ? bareWeaponCurveIdentity(option, engine) : undefined;
  const armor = bareArmorConstant && engine ? bareArmorConstantCurveIdentity(option, engine, typeof bareArmorConstant === "string") : undefined;
  const crafted = bareArmorConstant === "curves-and-missives" && engine && !option.customization ? armorMissiveInputs(option, engine) : undefined;
  const missive = crafted && engine ? ["armor-missive-v1", option.candidate.itemId, crafted.level, crafted.stats,
    crafted.missive.bonusIds, auctionNativeItemOptions(crafted.missive, engine)] : undefined;
  const durability = groupIndestructible && engine && !option.customization ? indestructibleItemIdentity(option, engine) : undefined;
  const effect = durability ?? missive ?? armor ?? weapon ?? suffix ?? curve ?? auctionSelectionEffectKey([option], option.customization ? undefined : engine, craftedSymmetry, groupUnusedScaling);
  return createHash("sha256").update(JSON.stringify([effect, constraints])).digest("hex");
}

/** Equal simulation effects are grouped only when their equip constraints also agree. */
export function auctionEffectGroups(options: AuctionGearOption[], slots: readonly string[],
  groupKey = auctionEffectGroupKey): AuctionEffectGroup[][] {
  const slot = symbols<string>(), effect = symbols<string>();
  const requested=new Set(slots);
  const axes=Array.from(requested,slot);
  const rows=new Float64Array(2*options.length);
  let p=0;
  for (const option of options) {
    const name=option.candidate.slotType;
    rows[p++]=slot(name);
    rows[p++]=requested.has(name) ? effect(groupKey(option)) : 0;
  }
  const assignment=gearNumbers(43,rows,axes,rows.length);
  const groups=axes.map(()=>[] as AuctionEffectGroup[]);
  options.forEach((option,i)=>{
    const axis=assignment[i*2], group=assignment[i*2+1];
    if(axis>=0) (groups[axis][group] ??= {options:[]}).options.push(option);
  });
  if (requested.size!==slots.length)
    return slots.map(name=>groups[slot(name)].map(group=>({options:group.options.slice()})));
  return groups;
}

type Purchase = { options: AuctionGearOption[]; costCopper: number };

/** Marshal the original order and UTF-16 IDs. Rust owns the live DP until it
 * returns an exact allocation or the caller cancels at a cooperative yield. */
export async function cheapestAuctionEffectSelection(groups: AuctionEffectGroup[], budgetCopper: number,
  signal: AbortSignal): Promise<Purchase | null> {
  signal.throwIfAborted();
  if (groups.length > 16) throw new Error("invalid_equipment_slots");
  const variants = symbols<string>();
  const options: AuctionGearOption[] = [];
  const lengths = groups.map(group => group.options.length);
  const count = lengths.reduce((n,x) => n+x,0);
  const pick = (reply: Float64Array) => {
    const picked = Array.from(reply.subarray(2), j => options[j]);
    picked.sort((a,b) => a.candidate.slotType.localeCompare(b.candidate.slotType));
    signal.throwIfAborted();
    return {options: picked, costCopper: reply[1]};
  };
  if (count >= 128) {
    const prices = new Float64Array(count*3);
    let p = 0;
    for (const group of groups) for (const o of group.options) {
      options.push(o);
      prices[p++] = numericField(o.auctionId);
      prices[p++] = numericField(o.costCopper);
      prices[p++] = numericField(o.quantity);
    }
    const result = gearNumbers(13,prices,[budgetCopper,...lengths],groups.length+2);
    if (result[0]) {
      for (let j = 256; j <= count; j += 256) {
        await new Promise<void>(resolve => setImmediate(resolve));
        signal.throwIfAborted();
      }
      return result[0] < 0 ? null : pick(result);
    }
    options.length = 0;
  }
  let size = 0;
  for (const group of groups) for (const o of group.options) size += 7 + o.id.length;
  const rows = new Float64Array(size);
  let i = 0;
  for (let slot = 0; slot < groups.length; slot++) for (const o of groups[slot].options) {
    options.push(o);
    rows[i++] = slot;
    rows[i++] = numericField(o.auctionId);
    rows[i++] = numericField(o.costCopper);
    rows[i++] = numericField(o.quantity);
    rows[i++] = numericField(o.candidate.itemId);
    rows[i++] = variants(o.variantKey);
    rows[i++] = o.id.length;
    for (let j = 0; j < o.id.length; j++) rows[i++] = o.id.charCodeAt(j);
  }
  const empty = new Float64Array(0);
  let reply = gearNumbers(10,rows,[groups.length,budgetCopper,options.length],groups.length+2);
  while (reply[0] === 0) {
    const token = reply[1];
    try {
      await new Promise<void>(resolve => setImmediate(resolve));
      signal.throwIfAborted();
    } catch (error) {
      gearNumbers(12,empty,[token],2);
      throw error;
    }
    reply = gearNumbers(11,empty,[token],groups.length+2);
  }
  if (reply[0] === -1) return null;
  if (reply[0] === -2) throw new Error("invalid_auction_selection");
  if (reply[0] === -3) throw new Error("invalid_budget");
  if (reply[0] !== 1 || reply.length !== groups.length+2) throw new Error("gear_core_allocation");
  return pick(reply);
}
