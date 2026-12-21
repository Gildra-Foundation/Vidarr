import type {FarmLoadout} from "../gearFarm/types";

// Keep mechanical identity independent of localized labels, prices and lot IDs.
export type RotationSwap = {key:string;slot:string;description:string};
export function rotationSwap(slot:string,description:string,...identity:unknown[]):RotationSwap {
  return {key:JSON.stringify([slot,...identity]),slot,description};
}

export function farmRotationSwaps(plan?:FarmLoadout):RotationSwap[] {
  if(!plan)return [];
  return [
    ...plan.items.map(({target:t,variantKey})=>rotationSwap(t.slotType,t.name+(t.itemLevel?" ("+t.itemLevel+")":""),
      "item",t.itemId,t.itemLevel,variantKey??[t.contextId,t.bonusIds?.slice().sort((a,b)=>a-b),t.modifiers?.slice().sort((a,b)=>a.type-b.type)],t.imported?.enchantId,t.imported?.gemIds)),
    ...plan.enhancements?.map(e=>rotationSwap(e.slotType,[e.enchant,...e.gems].filter(Boolean).join(" · "),
      "enhancement",e.enchant,...e.gems))??[],
  ];
}

export function rotationDifferences(before:RotationSwap[],after:RotationSwap[],label:(s:RotationSwap)=>string,variant:string){
  const remaining=after.slice();
  const removed=before.filter(item=>{
    const i=remaining.findIndex(other=>other.key===item.key);
    if(i<0)return true;
    remaining.splice(i,1);
    return false;
  });
  const result=removed.map(item=>{
    const text=label(item);
    const i=remaining.findIndex(other=>label(other)===text);
    if(i<0)return "− "+text;
    remaining.splice(i,1);
    return text+" ("+variant+")";
  });
  return result.concat(remaining.map(item=>"+ "+label(item)));
}
