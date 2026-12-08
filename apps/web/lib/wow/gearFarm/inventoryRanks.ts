import type {ExportItem,InventoryExport} from "../gear/simcImport";
import type {FarmSeason} from "./season";
import {highWatermark,upgradeSteps,type Resources} from "./resources";

// Only replace a single, fully identified rank. Preserve the order of every
// unrelated bonus. A crafted or ambiguous item still gets its original probe.
export function inventoryRanks(live:FarmSeason,row:ExportItem,slot:string,settings:Resources|null,marks:InventoryExport["marks"]) {
  const item=live.items.get(row.id);
  if(!item||row.craftingQuality||row.craftedStats||row.redirectedBaseStats)return [];
  const bonuses=row.bonusIds.map(id=>live.bonuses[id]);
  if(bonuses.some(b=>!b||b.dropLevelCurve)||bonuses.filter(b=>b.upgrade||b.itemLevel).length!==1)return [];
  const index=bonuses.findIndex(b=>b.upgrade);
  const bonus=bonuses[index],origin=bonus?.upgrade;
  if(!origin||origin.seasonId!==37||origin.bonusId!==row.bonusIds[index]||
     bonus.itemLevel?.squishEra!==2||bonus.itemLevel.amount!==origin.itemLevel||
     !live.tracks[origin.group]?.some(r=>r.bonusId===origin.bonusId&&r.group===origin.group&&
       r.seasonId===origin.seasonId&&r.level===origin.level&&r.itemLevel===origin.itemLevel))return [];
  const watermark=highWatermark(marks,slot,item.inventoryType);
  return upgradeSteps(live,origin.bonusId,settings,watermark,row.npc).map(step=>({
    ...step,bonusIds:row.bonusIds.map((id,i)=>i===index?step.bonusId:id),inventoryType:item.inventoryType,
  }));
}

type WornItem={
  slot?:{type?:string};item?:{id?:number};bonus_list?:number[];
  enchantments?:{enchantment_id?:number;enchantment_slot?:{id?:number}}[];
  sockets?:{item?:{id?:number}}[];
};
export function matchesEquipped(row:ExportItem,equipment:WornItem[]){
  const current=equipment.find(e=>e.slot?.type===row.slot);
  if(!current||current.item?.id!==row.id||!current.bonus_list)return false;
  const enchants=current.enchantments?.filter(e=>e.enchantment_slot?.id===0)??[];
  const gems=current.sockets?.map(s=>s.item?.id??0)??[];
  while(gems.at(-1)===0)gems.pop();
  return enchants.length<=1&&enchants[0]?.enchantment_id===row.enchantId&&
    gems.join()===(row.gemIds??[]).join()&&
    [...current.bonus_list].sort().join()===[...row.bonusIds].sort().join();
}
