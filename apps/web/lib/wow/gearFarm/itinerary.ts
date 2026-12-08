import {supportsHealerRoute} from "./role";
import {itineraryCopy} from "./itineraryCopy";
import {isConfirmedFarmUpgrade} from "./recommendations";
import type {FarmActivity,FarmTarget,GearFarmResult} from "./types";

import {tankRouteEligible} from "./tankComparison";

export function routeTarget(t:FarmTarget) {
  if(t.roleGain?.metric==="stamina")return tankRouteEligible(t.tank);
  return t.roleGain?supportsHealerRoute(t):isConfirmedFarmUpgrade(t);
}

export function dungeonPriority(activities:FarmActivity[],done:number[]=[]) {
  return activities.filter(a=>a.group==="dungeon" && a.access==="level_condition_met").map(activity=>{
    const useful=activity.targets.filter(t=>!done.includes(t.itemId) && routeTarget(t));
    // Multiple upgrade ranks, ring slots and Catalyst transformations are
    // different uses of a single drop, not additional chances to get loot.
    const count=new Set(useful.map(t=>t.catalyst?.itemId??t.itemId)).size;
    const gain=Math.max(0,...useful.map(t=>t.deltaPercent??t.roleGain?.model?.percent??0));
    return {activity,count,gain};
  }).filter(r=>r.count).sort((a,b)=>b.count-a.count || b.gain-a.gain || a.activity.id.localeCompare(b.activity.id));
}
export function otherSources(activities:FarmActivity[],id:string,target:FarmTarget,expense?:(t:FarmTarget)=>string) {
  const sources=new Set<string>();
  for (const a of activities) {
    if (a.access!=="level_condition_met")continue;
    for(const t of a.targets) {
      if (t.itemId!==target.itemId || t.slotType!==target.slotType || t.itemLevel!==target.itemLevel ||
          !t.itemLevel || !t.evidence || t.verification==="scaling_unverified" ||
          (a.id===id && t.encounterId===target.encounterId && t.catalyst?.itemId===target.catalyst?.itemId && t.tokenId===target.tokenId)) continue;
      sources.add([a.name,t.encounterName,t.tokenName,expense ? expense(t) : t.catalyst?.name].filter(Boolean).join(" · "));
    }
  }
  return [...sources];
}
export function actionList(result:GearFarmResult,done:number[],ru:boolean,cost:(n:number)=>string,expense:(t:FarmTarget,ru:boolean)=>string) {
  const plan=result.plan;
  if(!plan || result.settings?.vault)return "";
  const lines:string[]=[];
  for(const id of [...plan.route,"auction"]) {
    const name=id==="auction" ? itineraryCopy[ru?"ru":"en"].market : result.activities.find(a=>a.id===id)?.name;
    const items=plan.items.filter(i=>i.activityId===id && !done.includes(i.target.itemId)).sort((a,b)=>a.target.encounterId-b.target.encounterId);
    for(const {target:t,priceCopper} of items) {
      lines.push([name,t.encounterName,t.tokenName,t.name,expense(t,ru),priceCopper?cost(priceCopper):""].filter(Boolean).join(" · "));
    }
  }
  for(const c of plan.consumables??[])lines.push([itineraryCopy[ru?"ru":"en"].market,c.quantity+" × "+(c.name??c.kind),cost(c.priceCopper)].join(" · "));
  return lines.join("\n");
}
