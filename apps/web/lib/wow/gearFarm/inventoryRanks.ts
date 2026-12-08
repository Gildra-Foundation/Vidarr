import type {ExportItem,InventoryExport} from "../gear/simcImport";
import type {FarmSeason} from "./season";
import {highWatermark,upgradeSteps,type Resources} from "./resources";

// Only replace a single, fully identified rank. Preserve the order of every
// unrelated bonus. A crafted or ambiguous item still gets its original probe.
export function inventoryRanks(live:FarmSeason,row:ExportItem,slot:string,settings:Resources,marks:InventoryExport["marks"]) {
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
  return upgradeSteps(live,origin.bonusId,settings,watermark).map(step=>({
    ...step,bonusIds:row.bonusIds.map((id,i)=>i===index?step.bonusId:id),inventoryType:item.inventoryType,
  }));
}
