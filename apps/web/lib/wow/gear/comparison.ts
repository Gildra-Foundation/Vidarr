import type {Edition} from "./slots";
import type {GearFarmResult} from "../gearFarm/types";

export type CombatIdentity = {
  edition:Edition; engine:string; profile:string; scenario:string; baseline:number;
};
export type Snapshot = CombatIdentity & {
  dps:number; cost:number; asOf:string;
  changes:{slot:string;name:string;source:string;price?:number;variant:string}[];
};

export function comparable(a:CombatIdentity,b:CombatIdentity) {
  return !!a.profile && !!a.engine && !!a.scenario && a.edition===b.edition && a.engine===b.engine &&
    a.profile===b.profile && a.scenario===b.scenario && a.baseline>0 && Number.isFinite(a.baseline) &&
    a.baseline===b.baseline;
}

export function differences(a:Snapshot,b:Snapshot) {
  const slots=[...new Set([...a.changes,...b.changes].map(x=>x.slot))];
  return {dps:comparable(a,b)?b.dps-a.dps:null,cost:b.cost-a.cost,
    slots:slots.map(slot=>({slot,left:a.changes.find(x=>x.slot===slot),right:b.changes.find(x=>x.slot===slot)}))
      .filter(({left,right})=>JSON.stringify(left)!==JSON.stringify(right))};
}

export function retailSnapshot(result?:GearFarmResult|null,choice?:"cheap"|"fast"|"dps"):Snapshot|undefined {
  const plan=choice?result?.alternatives?.[choice]:result?.plan;
  if (!result || !plan?.items || !Number.isFinite(plan.dps))return;
  return {edition:"retail",engine:result.engine??"",profile:result.profileFingerprint,
    scenario:result.settings?.scenario??"single-target",baseline:result.baselineDps??0,
    dps:plan.dps,cost:plan.costCopper,asOf:result.market?.updatedAt??result.checkedAt,
    changes:plan.items.map(({activityId,target:t,priceCopper,variantKey,auctionId})=>{
      const source=auctionId?"#"+auctionId:[result.activities.find(x=>x.id===activityId)?.name,t.encounterName,t.tokenName].filter(Boolean).join(" · ");
      const enhancement=plan.enhancements?.find(e=>e.slotType===t.slotType);
      return {slot:t.slotType,name:[t.name,t.itemLevel,enhancement?.enchant,...(enhancement?.gems??[])].filter(Boolean).join(" · "),
        source,price:priceCopper,variant:JSON.stringify([t.itemId,t.bonusIds,t.modifiers,t.contextId,variantKey,t.upgrade,t.catalyst])};
    })};
}
