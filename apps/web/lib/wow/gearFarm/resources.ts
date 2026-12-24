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

// Enum.ItemRedundancySlot, not inventory indices. The game already
// computes a shared high watermark for each pair of rings or trinkets.
const redundancy:Record<string,number>={HEAD:0,NECK:1,SHOULDER:2,CHEST:3,WAIST:4,LEGS:5,FEET:6,WRIST:7,HANDS:8,
  FINGER_1:9,FINGER_2:9,TRINKET_1:10,TRINKET_2:10,BACK:11};
type Marks=import("../gear/simcImport").InventoryExport["marks"];
export function highWatermark(marks:Marks|undefined,slot:string,inventoryType:number) {
  const level=(key:number)=>{
    const value=marks?.[key]?.character;
    return value&&Number.isSafeInteger(value)&&value>0&&value<=1000?value:0;
  };
  if(Object.hasOwn(redundancy,slot))return level(redundancy[slot]);
  if(slot!=="MAIN_HAND"&&slot!=="OFF_HAND")return 0;
  // Blizzard_ItemUpgradeUI/Mainline/Blizzard_ItemUpgradeUI.lua, WeaponSetHighWatermarkSlots.
  // A pair proves only its lower rank. Never turn partial two-hand or account discounts into free ranks.
  if(inventoryType===17||inventoryType===15)return slot==="MAIN_HAND"?level(12):0;
  if(inventoryType===21&&slot!=="MAIN_HAND")return 0;
  if([14,22,23].includes(inventoryType)&&slot!=="OFF_HAND")return 0;
  // RangedRight (26) covers both wands and two-handed ranged weapons.
  if(![13,14,21,22,23].includes(inventoryType))return 0;
  return Math.max(level(12),Math.min(level(14),level(15)),Math.min(level(13),level(16)));
}
export function upgradeSteps(data:FarmSeason,bonusId:number,settings:Resources|null,watermark=0,npc?:import("../gear/simcImport").NpcStep[]) {
  const origin=data.bonuses[bonusId]?.upgrade;
  if (!origin || origin.seasonId!==37) return [];
  const crest=currencies[origin.group-615];
  if(!crest || (!npc&&!settings?.[crest]&&!watermark))return [];
  if(npc&&npc.length!==6-origin.level)return [];
  const steps: {bonusId:number; level:number; upgrade:NonNullable<FarmTarget["upgrade"]>}[]=[];
  let cost=0,baseCost=0;
  for(let n=origin.level+1;n<=6;n++){
    const rank=data.tracks[origin.group]?.find(r=>r.level===n && r.group===origin.group && r.seasonId===37);
    const bonus=rank && data.bonuses[rank.bonusId];
    if(!rank || !rank.currency || rank.currency.id!==3443+origin.group-615 ||
        !Number.isSafeInteger(rank.currency.amount) || rank.currency.amount<=0 ||
        bonus?.itemLevel?.squishEra!==2 || bonus.itemLevel.amount!==rank.itemLevel ||
        bonus.upgrade?.group!==origin.group || bonus.upgrade.level!==n || bonus.upgrade.seasonId!==37) {
      if(npc)return [];
      break;
    }
    baseCost+=rank.currency.amount;
    if(npc){
      const step=npc[n-origin.level-1];
      if(!step||step.rank!==n||step.increment!==rank.itemLevel-origin.itemLevel||step.currency!==rank.currency.id||
        !Number.isSafeInteger(step.cost)||step.cost<0||step.cost>rank.currency.amount||
        step.discounted!==(step.cost<rank.currency.amount))return [];
      cost+=step.cost;
    }else if(rank.itemLevel>watermark)cost+=rank.currency.amount;
    // Check the entire quote even when the last ranks are out of budget.
    if(settings&&cost>(settings[crest]??0))continue;
    steps.push({bonusId:rank.bonusId,level:rank.itemLevel,upgrade:{crest,cost,...(npc?{npc:true as const}:{}),
      ...(cost<baseCost?{baseCost,...(npc?{}:{watermark})}:{}),from:origin.itemLevel,rank:n}});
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

// Midnight season 2 IDs from Simulationcraft.upgradeCurrencies and catalystCurrencies.
export function importedResources(balances:Record<number,number>) {
  const values:Resources={};
  for(const [i,key] of resourceKeys.entries()) {
    const n=balances[key==="charges"?3465:3443+i];
    if(Number.isSafeInteger(n)&&n>=0)values[key]=Math.min(n,key==="charges"?8:9999);
  }
  return values;
}

// SimC omits zero crest balances. A successful export replaces the whole
// budget. Removing it also removes the balances it supplied.
export function replaceImportedBudget(settings:GearFarmSettings, snapshot?:{importId:string;resources:Resources}) {
  const next={...settings};
  delete next.importId;
  for(const key of resourceKeys)delete next[key];
  if(snapshot){
    next.importId=snapshot.importId;
    for(const key of resourceKeys)if(snapshot.resources[key])next[key]=snapshot.resources[key];
  }
  return next;
}
