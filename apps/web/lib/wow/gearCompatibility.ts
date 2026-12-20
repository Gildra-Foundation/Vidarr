import { gearNumbers, numericField } from "./auctionGearCore";
/** Catalog imports contain both DB2 numeric inventory IDs and Battle.net enum codes. */
export function normalizeInventoryType(value: unknown): number {
  const codes: Record<string, number> = {
    NON_EQUIP: 0,
    HEAD: 1,
    NECK: 2,
    SHOULDER: 3,
    SHOULDERS: 3,
    BODY: 4,
    CHEST: 5,
    WAIST: 6,
    LEGS: 7,
    FEET: 8,
    WRIST: 9,
    WRISTS: 9,
    HAND: 10,
    HANDS: 10,
    FINGER: 11,
    TRINKET: 12,
    WEAPON: 13,
    SHIELD: 14,
    RANGED: 15,
    CLOAK: 16,
    TWOHWEAPON: 17,
    BAG: 18,
    TABARD: 19,
    ROBE: 20,
    WEAPONMAINHAND: 21,
    WEAPONOFFHAND: 22,
    HOLDABLE: 23,
    AMMO: 24,
    THROWN: 25,
    RANGEDRIGHT: 26,
    QUIVER: 27,
    RELIC: 28
  };
  if (typeof value === "string" && Object.hasOwn(codes, value)) return codes[value];
  const n = typeof value === "number" ? value : typeof value === "string" && /^\d+$/.test(value) ? Number(value) : -1;
  return Number.isSafeInteger(n) && n >= 0 && n <= 28 ? n : -1;
}
const slots = ["HEAD","NECK","SHOULDER","CHEST","WAIST","LEGS","FEET","WRIST","HANDS",
  "FINGER_1","FINGER_2","TRINKET_1","TRINKET_2","BACK","MAIN_HAND","OFF_HAND"];
const empty = new Float64Array(0);
const rejections = [null,"specialization_unverified","slot_mismatch","weapon_not_supported",
  "armor_specialization_mismatch","shield_not_supported","held_offhand_not_supported",
  "weapon_specialization_mismatch","two_hand_required","one_hand_required","dagger_required","offhand_weapon_not_supported"] as const;
export const isTwoHandWeapon = (inventory: number) => Boolean(gearNumbers(20,empty,[numericField(inventory)],1)[0]);
export const supportsTitanGrip = (spec: number, subclass: number) =>
  Boolean(gearNumbers(20,empty,[numericField(spec),numericField(subclass)],1)[0]);

// One lookup table for all inventory codes. Cache only fixed-size slot labels,
// so a fresh auction never retains catalog entries from the previous request.
const inventoryTables = new Map<string,Float64Array>();
export function auctionSummarySlotMatch(inventory: unknown, selected: readonly string[]): boolean | undefined {
  const type = normalizeInventoryType(inventory);
  if (type < 0) return;
  const key = JSON.stringify(selected);
  let table = inventoryTables.get(key);
  if (!table) {
    table = gearNumbers(21,empty,selected.map(slot => slots.indexOf(slot)),29);
    if (inventoryTables.size >= 64) inventoryTables.clear();
    inventoryTables.set(key,table);
  }
  return table[type] < 0 ? undefined : Boolean(table[type]);
}

export function equipmentCompatibility(input: {
  classId: number;
  specId: number;
  slotType: string;
  itemClassId: number;
  itemSubclassId: number;
  inventoryType: number;
}) {
  const reason = gearNumbers(20,empty,[numericField(input.classId),numericField(input.specId),
    slots.indexOf(input.slotType),numericField(input.itemClassId),numericField(input.itemSubclassId),numericField(input.inventoryType)],1)[0];
  return rejections[reason];
}
export type GearLoadoutItem = {
  slotType: string;
  itemId: number;
  inventoryType: number;
  itemSubclassId: number;
  uniqueEquipped?: boolean;
  limitCategoryId?: number;
  limitQuantity?: number;
};
export function validateGearLoadout(items: GearLoadoutItem[], specId: number) {
  const slots = new Set<string>(),
    counts = new Map<string, number>();
  for (const item of items) {
    if (slots.has(item.slotType)) throw new Error("duplicate_equipment_slot");
    slots.add(item.slotType);
    counts.set(`item:${item.itemId}`, (counts.get(`item:${item.itemId}`) ?? 0) + 1);
    if (item.limitCategoryId) counts.set(`category:${item.limitCategoryId}`, (counts.get(`category:${item.limitCategoryId}`) ?? 0) + 1);
  }
  for (const item of items) {
    if (item.uniqueEquipped && counts.get(`item:${item.itemId}`)! > 1) throw new Error("unique_equipped_conflict");
    if (item.limitCategoryId && counts.get(`category:${item.limitCategoryId}`)! > (item.limitQuantity ?? 1)) throw new Error("unique_equipped_conflict");
  }
  const main = items.find(item => item.slotType === "MAIN_HAND"),
    off = items.find(item => item.slotType === "OFF_HAND");
  if (off && isTwoHandWeapon(off.inventoryType) && !supportsTitanGrip(specId, off.itemSubclassId)) throw new Error("offhand_weapon_not_supported");
  if (main && off && isTwoHandWeapon(main.inventoryType)) {
    if (!supportsTitanGrip(specId, main.itemSubclassId) || ![13, 17, 22].includes(off.inventoryType)) throw new Error("two_hand_offhand_conflict");
  }
}
