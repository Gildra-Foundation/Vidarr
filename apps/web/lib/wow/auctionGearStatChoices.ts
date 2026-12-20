import { gearNumbers, numericField, symbols } from "./auctionGearCore";
import { auctionStatFields } from "./auctionGearWeights";
import { armorEnchantGroup } from "./auctionEnhancementCatalog";
import type { AuctionGearOption } from "./auctionGearTypes";

// Single-position armor only. Paired slots can compete for the same physical lot.
const armorSlots = new Set(["HEAD", "SHOULDER", "CHEST", "WRIST", "HANDS", "WAIST", "LEGS", "FEET", "BACK"]);
const fields = auctionStatFields.slice(0,13);

function statChoice(option: AuctionGearOption, enhanced: boolean) {
  const { candidate } = option, restrictions = candidate.constraints;
  if (!armorSlots.has(candidate.slotType) || candidate.itemClassId !== 4 || option.customization ||
      restrictions.uniqueEquipped || restrictions.limitCategoryId || restrictions.setId || restrictions.setName || restrictions.crafted) return;
  const variant = candidate.variants.find(v => v.key === option.variantKey);
  const r = variant?.resolution, e = r?.enhancements;
  if (!r || !r.nativeNoItemEffects || r.effects?.length || e?.status !== "verified" ||
      e.socketCount || e.socketBonusId || e.requiredProfessionId || r.weapon) return;
  const scrolls = enhanced && variant && armorEnchantGroup({ itemClassId: candidate.itemClassId,
    itemSubclassId: candidate.itemSubclassId, inventoryType: candidate.inventoryType, itemLevel: variant.itemLevel });
  if (enhanced && !scrolls) return;
  const stats = Object.entries(r.stats).filter(([, amount]) => amount !== 0);
  const fixed = stats.filter(([key]) => !fields.includes(key)).sort(([a],[b]) => a.localeCompare(b));
  if (fixed.some(([,v]) => !Number.isSafeInteger(v) || v < 0)) return;
  return { stats: r.stats, group: JSON.stringify([candidate.slotType, candidate.itemSubclassId,
    candidate.inventoryType, r.engine, fixed, scrolls, enhanced && r.effectsVerified === true]) };
}

/** A bounded proposal for equipment or equipment with enhancements. Keep every price/stat trade-off and every
 * unverified item. The full native traversal always receives the original pool. */
export function quickAuctionStatChoices(options: AuctionGearOption[], measuredDps?: (option: AuctionGearOption) => number | undefined, enhanced = false) {
  const group = symbols<string>();
  const rows = new Float64Array(options.length * (fields.length+3));
  const ids: string[] = [];
  let i = 0;
  for (const option of options) {
    const row = statChoice(option, enhanced);
    if (!row) continue;
    ids.push(option.id);
    rows[i++] = group(row.group);
    rows[i++] = numericField(option.costCopper);
    rows[i++] = measuredDps?.(option) ?? NaN;
    for (const key of fields) rows[i++] = Object.hasOwn(row.stats,key) ? numericField(row.stats[key]) : 0;
  }
  if (ids.length < 2) return options;
  const rejected = gearNumbers(16,rows.subarray(0,i),[],ids.length);
  const deferred = new Set(Array.from(rejected,index => ids[index]));
  return deferred.size ? options.filter(option => !deferred.has(option.id)) : options;
}
