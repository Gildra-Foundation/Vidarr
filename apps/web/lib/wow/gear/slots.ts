export type Edition = "retail" | "forever";

export const retailSlots = [
  "HEAD", "NECK", "SHOULDER", "BACK", "CHEST", "WRIST", "HANDS", "WAIST",
  "LEGS", "FEET", "FINGER_1", "FINGER_2", "TRINKET_1", "TRINKET_2", "MAIN_HAND", "OFF_HAND"
] as const;
export const foreverSlots = [...retailSlots, "RANGED"] as const;
export const slotsByEdition = {retail:retailSlots, forever:foreverSlots};
export type GearSlot = typeof foreverSlots[number];
export const foreverWireSlots = [
  "Head","Neck","Shoulder","Back","Chest","Wrist","Hands","Waist","Legs","Feet",
  "Finger1","Finger2","Trinket1","Trinket2","MainHand","OffHand","Ranged"
] as const;

export function parseSlots<E extends Edition>(edition:E, value:unknown): (typeof slotsByEdition)[E][number][] {
  const valid:readonly GearSlot[] = slotsByEdition[edition];
  if (!Array.isArray(value) || !value.length || value.length>valid.length ||
      new Set(value).size!==value.length || value.some(slot=>!valid.includes(slot))) {
    throw new Error("invalid_equipment_slots");
  }
  return valid.filter(slot=>value.includes(slot)) as (typeof slotsByEdition)[E][number][];
}

export function foreverSlot(raw:unknown) {
  const index = typeof raw==="string" ? foreverWireSlots.findIndex(name=>name===raw) : raw;
  if (typeof index!=="number" || !Number.isInteger(index) || !foreverSlots[index]) throw new Error("invalid_equipment_slots");
  return foreverSlots[index];
}
