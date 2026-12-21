import {normalizeInventoryType, type GearLoadoutItem} from "./gearCompatibility";

// A missing catalog record need not invalidate an authenticated equipped
// item. Keep the actual instance in the baseline. Grouped unique limits
// cannot be reconstructed from their localized names alone.
export function snapshotLoadout(value: unknown): GearLoadoutItem {
  const item = value as {item?:{id:number}; slot?:{type:string}; inventory_type?:{type:string};
    item_class?:{id:number}; item_subclass?:{id:number}; unique_equipped?:string};
  const slot = item?.slot?.type, inventoryType = normalizeInventoryType(item?.inventory_type?.type);
  const id = item?.item?.id, subclass = item?.item_subclass?.id;
  const slots: Record<string,number[]> = {HEAD:[1],NECK:[2],SHOULDER:[3],BACK:[16],CHEST:[5,20],
    WRIST:[9],HANDS:[10],WAIST:[6],LEGS:[7],FEET:[8],FINGER_1:[11],FINGER_2:[11],TRINKET_1:[12],
    TRINKET_2:[12],MAIN_HAND:[13,15,17,21,26],OFF_HAND:[13,14,17,22,23]};
  if (!slot || !slots[slot]?.includes(inventoryType) || !Number.isSafeInteger(id) || Number(id)<=0 ||
      !Number.isSafeInteger(subclass) || Number(subclass)<0 ||
      item.item_class?.id !== ([13,15,17,21,22,26].includes(inventoryType)?2:4) ||
      (item.unique_equipped && !/^(Unique-Equipped|Уникальный использующийся предмет|Уникальный предмет экипировки)$/iu.test(item.unique_equipped)))
    throw new Error("equipment_constraints_unverified");
  return {slotType:slot,itemId:id!,inventoryType,itemSubclassId:subclass!,uniqueEquipped:!!item.unique_equipped};
}
