import {ratingPercent} from "./ratingPercent";

// SimC 2353129, first effects of 183997, 77495, 271534, 77226, 117907 and
// 363510. The cases vary conditions; they are not probabilities of uptime.
const definitions={
  65:{coefficient:1.5,spell:19750,keys:["halfLight","fullLight"]},
  105:{coefficient:1.311,spell:8936,keys:["firstHot","allHots"]},
  256:{coefficient:1.35,spell:2061,keys:["grace"]},
  264:{coefficient:3,spell:8004,keys:["deep"]},
  270:{coefficient:31.185,spell:116670,keys:["gust"]},
  1468:{coefficient:1.8,spell:361509,keys:["halfLife","fullLife"]},
} as const;
type Spec=keyof typeof definitions;
export type MasteryKey=(typeof definitions)[Spec]["keys"][number];
export type MasteryCase={key:MasteryKey;rate:number;health:number};
type Inputs={spec:number;rating:number;bonus:number;value:number;health:number;grace?:boolean};

export function validCase(spec:number,c:MasteryCase) {
  return !!c&&Number.isSafeInteger(spec)&&definitions[spec as Spec]?.keys.some(k=>k===c.key)&&
    Number.isFinite(c.rate)&&c.rate>0&&Number.isSafeInteger(c.health)&&c.health>0;
}

export function masteryScenarios(inputs:Inputs,change:number,spell?:number) {
  if(!inputs||!Number.isSafeInteger(inputs.spec))return;
  const {spec,rating,bonus,value,health,grace}=inputs;
  const def=definitions[spec as Spec];
  if(!def||(spell!==undefined&&def.spell!==spell)||(spec===256&&grace!==true)||
     !Number.isSafeInteger(change)||!Number.isSafeInteger(rating)||!Number.isSafeInteger(health)||health<=0||
     !Number.isFinite(bonus)||!Number.isFinite(value)||value<=bonus||bonus<0||
     Math.min(rating,rating+change)<0||Math.max(rating,rating+change)>9200)return;
  // Preserve the character's non-rating contribution. It varies by spec
  // and talents. Only the rating component changes with the item.
  const contribution=(n:number)=>def.coefficient*ratingPercent(n/46);
  const old=contribution(rating);
  if(Math.abs(bonus-old)>=.001)return;
  const rates=[value/100,(value+contribution(rating+change)-old)/100];
  if(!rates.every(v=>Number.isFinite(v)&&v>0))return;
  return def.keys.map(key=>rates.map(rate=>({key,rate,health})));
}

export function masteryMultiplier(c:MasteryCase,debt:number,hots:number,atonement:boolean) {
  const missing=Math.min(1,debt/c.health);
  switch(c.key){
    case "halfLight":return 1+c.rate/2;
    case "fullLight":return 1+c.rate;
    // The tooltip specifies diminishing benefits for further HoTs but gives
    // no curve. Compare the first effect alone and SimC's full stack model.
    case "firstHot":return hots?1+c.rate:1;
    case "allHots":return 1+c.rate*hots;
    case "grace":return atonement?1+c.rate:1;
    case "deep":return 1+c.rate*missing;
    case "halfLife":return missing>.5?1+c.rate:1;
    case "fullLife":return missing>0?1+c.rate:1;
    case "gust":return 1; // Separate direct heal, never a global multiplier.
  }
}
