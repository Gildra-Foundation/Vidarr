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
