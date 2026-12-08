import type {FarmTarget,GearFarmSettings} from "./types";
import type {FarmSeason} from "./season";

export const currencies = ["veteran","champion","hero","myth"] as const;
export type Crest = typeof currencies[number];
export const resourceKeys = [...currencies,"charges"] as const;
export type Resources = Partial<Record<typeof resourceKeys[number],number>>;
export function resourceCost(items:FarmTarget[],settings:GearFarmSettings) {
  const used:Resources={};
  for(const item of items) {
    if(item.catalyst) used.charges=(used.charges??0)+1;
    const u=item.upgrade;
    if(u) used[u.crest]=(used[u.crest]??0)+u.cost;
  }
  for(const key of resourceKeys) if((used[key]??0)>(settings[key]??0)) throw new Error("resource_budget");
  return used;
}

// Charge the full base cost. Armory doesn't expose the character's
// high-water marks or account discounts. Never assume a free rank.
export function upgradeSteps(data:FarmSeason,bonusId:number,settings:Resources) {
  const origin=data.bonuses[bonusId]?.upgrade;
  if (!origin || origin.seasonId!==37) return [];
  const crest=currencies[origin.group-615];
  if(!crest || !settings[crest])return [];
  const steps=[];
  let cost=0;
  for(let n=origin.level+1;n<=6;n++){
    const rank=data.tracks[origin.group]?.find(r=>r.level===n && r.group===origin.group && r.seasonId===37);
    const bonus=rank && data.bonuses[rank.bonusId];
    if(!rank || !rank.currency || rank.currency.id!==3443+origin.group-615 ||
        !Number.isSafeInteger(rank.currency.amount) || rank.currency.amount<=0 ||
        bonus?.itemLevel?.squishEra!==2 || bonus.itemLevel.amount!==rank.itemLevel ||
        bonus.upgrade?.group!==origin.group || bonus.upgrade.level!==n || bonus.upgrade.seasonId!==37) break;
    cost+=rank.currency.amount;
    if(cost>settings[crest]!)break;
    steps.push({bonusId:rank.bonusId,level:rank.itemLevel,upgrade:{crest,cost,from:origin.itemLevel,rank:n}});
  }
  return steps;
}

export function catalystOutputs(data: FarmSeason,classId:number) {
  const slots:Record<number,string>={1:"HEAD",3:"SHOULDER",5:"CHEST",20:"CHEST",7:"LEGS",10:"HANDS"};
  const outputs=new Map<string,number[]>();
  for (const item of data.items.values()) {
    const slot=slots[item.inventoryType];
    if (!slot || !item.itemSetId || !item.allowableClasses?.includes(classId) ||
        !item.sources?.some(s=>s.instanceId===-100 && s.encounterId===-100)) continue;
    outputs.set(slot,[...(outputs.get(slot)??[]),item.id]);
  }
  return new Map([...outputs].flatMap(([slot,ids])=>ids.length===1 ? [[slot,ids[0]] as const] : []));
}
