import assert from "node:assert/strict";
import { test } from "node:test";
import { prepareGearChange, resolveGearLoadout } from "../../../lib/wow/gearSimulation.ts";

function selection(slotType, itemId, specId = 72, inventoryType = 11) {
  return {
    candidate: {
      eligible: true, itemId, slotType, inventoryType, itemSubclassId: 1,
      constraints: { uniqueEquipped: true, limitCategoryId: itemId },
      compatibility: { specId }, variants: [{ key: "stock", bonusIds: [123] }],
    },
    variantKey: "stock",
  };
}

test("A simultaneous unique swap is legal, duplicate purchases and bad sockets are not", () => {
  const loadout = [{ slotType: "FINGER_1", itemId: 1 }, { slotType: "FINGER_2", itemId: 2 }];
  const equipment = { equipped_items: loadout.map(x => ({ item: { id: x.itemId }, slot: { type: x.slotType } })) };
  const input = { loadout, equipment, specId: 72, selections: [selection("FINGER_1", 2), selection("FINGER_2", 1)] };
  assert.deepEqual(resolveGearLoadout(input).changes.map(c => c.itemId), [2, 1]);
  assert.throws(() => resolveGearLoadout(input, ["FINGER_2"]), /equipment_slot_locked/);
  assert.throws(() => prepareGearChange({ ...input.selections[0], equipment, loadout, slotType: "FINGER_1" }), /unique_equipped_conflict/);
  assert.throws(() => resolveGearLoadout({ ...input, selections: [input.selections[0], selection("FINGER_2", 2)] }), /unique_equipped_conflict/);
  input.selections[0].customization = { gemIds: [-1] };
  assert.throws(() => resolveGearLoadout(input), /invalid_gems_for_slot/);
});

test("Locked offhands and a change for another specialization are checked", () => {
  const input = { specId: 71, selections: [selection("MAIN_HAND", 4, 71, 17)], equipment: {},
    loadout: [{ slotType: "OFF_HAND", itemId: 8, inventoryType: 13, itemSubclassId: 1 }] };
  assert.throws(() => resolveGearLoadout(input, ["MAIN_HAND"]), /equipment_slot_locked/);
  assert.deepEqual(resolveGearLoadout(input, ["MAIN_HAND", "OFF_HAND"]).removedSlots, ["OFF_HAND"]);
  assert.throws(() => resolveGearLoadout({ ...input, specId: 72 }), /two_hand_offhand_conflict/);
});
