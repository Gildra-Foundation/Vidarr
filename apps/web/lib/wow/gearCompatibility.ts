import { gearNumbers, numericField, maxTableCells } from "./auctionGearCore";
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
const equipmentErrors = ["","duplicate_equipment_slot","unique_equipped_conflict",
  "offhand_weapon_not_supported","two_hand_offhand_conflict","equipment_slot_locked"];

export function encodeEquipment(items: GearLoadoutItem[], selected?: readonly string[]) {
  const rows = new Float64Array(items.length*8);
  let custom: string[] | undefined;
  let i = 0;
  for (const item of items) {
    let slot = slots.indexOf(item.slotType);
    if (slot < 0) {
      custom ??= [];
      if (!custom.includes(item.slotType)) custom.push(item.slotType);
      slot = slots.length + custom.indexOf(item.slotType);
    }
    rows[i++] = slot;
    rows[i++] = item.itemId;
    rows[i++] = numericField(item.inventoryType);
    rows[i++] = numericField(item.itemSubclassId);
    rows[i++] = Number(!!item.uniqueEquipped);
    rows[i++] = item.limitCategoryId || 0;
    rows[i++] = item.limitQuantity ?? 1;
    rows[i++] = Number(!!selected && !selected.includes(item.slotType));
  }
  return rows;
}

function equipmentInput(items: GearLoadoutItem[], specId: number, mode: 0 | 1 | 2, baseCount = 0, selected?: readonly string[]) {
  const rows = encodeEquipment(items,selected);
  const reply = gearNumbers(22,rows,[mode,numericField(specId),baseCount,
    Number(!!selected && !selected.includes("OFF_HAND"))],3+items.length);
  if (reply[0]) throw new Error(equipmentErrors[reply[0]]);
  return reply;
}

export function validateGearLoadout(items: GearLoadoutItem[], specId: number) {
  equipmentInput(items,specId,0);
}

export function firstPurchaseConflict(items: GearLoadoutItem[], specId: number) {
  const reply = equipmentInput(items,specId,2);
  return reply[1] ? items[reply[1]-1].slotType : undefined;
}

export function resolveEquipment(base: GearLoadoutItem[], changes: GearLoadoutItem[], specId: number, selected?: readonly string[]) {
  const items = base.concat(changes);
  const reply = equipmentInput(items,specId,1,base.length,selected);
  return {removeOffhand: !!reply[1], removesEquipped: !!reply[2], final: Array.from(reply.subarray(3),i => items[i])};
}

/** Index space belongs to this snapshot alone. The reserved 16 pick cells
 * keep the combined input and output allocation constant across calls. */
export function preparedEquipment(base: GearLoadoutItem[], choices: GearLoadoutItem[], specId: number, selected: readonly string[],
    raw: {slot?: {type?: string};item?: {id?: number}}[]) {
  const offset = 4+2*raw.length;
  const data = new Float64Array(offset+8*(base.length+choices.length));
  data.set([specId,base.length,Number(!selected.includes("OFF_HAND")),raw.length]);
  raw.forEach((row,i) => {
    data[4+2*i] = slots.indexOf(row.slot?.type ?? "");
    data[5+2*i] = row.item?.id ?? NaN;
  });
  data.set(encodeEquipment(base.concat(choices),selected),offset);
  const resolve = (picks: number[]) => {
    const reply = gearNumbers(24,data,picks,3+base.length+32-picks.length);
    if (reply[0]) throw new Error(equipmentErrors[reply[0]]);
    const final: GearLoadoutItem[] = [];
    for (let i=3;i<reply.length;i++) {
      const index = reply[i];
      final.push(index < base.length ? base[index] : {...choices[picks[index-base.length]-base.length]});
    }
    return {loadout:final,removedSlots:reply[2] ? ["OFF_HAND"] : []};
  };
  return Object.assign(resolve, {
    compatible: (picks: number[]) => gearNumbers(54,data,picks,3+base.length+32-picks.length)[0] === 0,
  });
}

/** An oversized snapshot would be re-uploaded in full on each visit.
 * In that case send just the equipped items and proposed replacements. */
export function equipmentChecks(base: GearLoadoutItem[], choices: GearLoadoutItem[], specId: number, selected: readonly string[]) {
  if (4+8*(base.length+choices.length)+3+base.length+32 <= maxTableCells) {
    return preparedEquipment(base,choices,specId,selected,[]).compatible;
  }
  return (picks: number[]) => {
    const rows = encodeEquipment(base.concat(picks.map(i=>choices[i-base.length])),selected);
    return gearNumbers(22,rows,[1,specId,base.length,Number(!selected.includes("OFF_HAND"))],3+base.length+picks.length)[0] === 0;
  };
}
