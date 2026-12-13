import {ratingPercent} from "./ratingPercent";
import {masteryScenarios,type MasteryCase} from "./healingMastery";
export {ratingPercent} from "./ratingPercent";
import {healingTrial,type HolyTalent} from "./healing";
import type {BattleNetCharacter} from "../battleNetCharacters";

type Rating={rating_normalized:number;value:number};
type Stats={character:{id:number};health:number;stamina:{effective:number};spell_power:number;
  versatility:number;versatility_damage_taken_bonus:number;versatility_healing_done_bonus:number;
  spell_haste:Rating;spell_crit:Rating;mastery?:Rating&{rating_bonus:number}};
export type RoleProfile={spec:number; stats:Stats; grace?:boolean; holy?:readonly HolyTalent[]|null};
export async function readRoleProfile(c:BattleNetCharacter,spec:number,token:string,signal:AbortSignal) {
  if(c.level!==90)return;
  try {
    const url=`https://${c.region}.api.blizzard.com/profile/wow/character/${encodeURIComponent(c.realm.slug)}/${encodeURIComponent(c.name.toLowerCase())}/statistics?namespace=profile-${c.region}&locale=en_GB`;
    const res=await fetch(url,{headers:{Authorization:"Bearer "+token},cache:"no-store",redirect:"error",signal:AbortSignal.any([signal,AbortSignal.timeout(6000)])});
    if(!res.ok)return;
    const stats=await res.json() as Stats;
    if(stats.character?.id===c.id)return {spec,stats};
  } catch {signal.throwIfAborted();}
}

// Direct PvE component only. SimC 1210-01 2353129 spell_query, effect 1.
// Living Flame has a separate cast spell (361469) and heal (361509).
const spells:Record<number,[number,number,number]>={
  1468:[361509,7.8,2],65:[19750,3.156,1.5],270:[116670,2.58,1.5],
  105:[8936,5.9,1.5],264:[8004,11,1.5],256:[2061,6.82,1.5],257:[2061,6.82,1.5],
};
// Holy only, level 90. SimC 12.1.7.71319 effect 68102 and combat ratings.
// Cross-check both the API rating contribution and the eight base points.
// Reject a different build, an unexplained modifier or missing values.
export function holyEchoRate(rating:number) {
  return Number.isSafeInteger(rating)&&rating>=0&&rating<=9200
    ? (8+ratingPercent(rating/46))*.908437/100 : NaN;
}

export function modelChange(profile:RoleProfile,role:string,delta:{gain:number;haste:number;crit:number;versatility:number;mastery?:number}) {
  const {stats:s,spec,holy}=profile;
  const spell=spells[spec];
  const rate=(stat:Rating,change:number,divisor:number)=>ratingPercent((stat.rating_normalized+change)/divisor)-ratingPercent(stat.rating_normalized/divisor);
  const factors:{power:number;haste:number;crit:number;vers:number}[]=[];
  const evaluate=(change:number)=>{
    const vers=ratingPercent((s.versatility+change*delta.versatility)/54)-ratingPercent(s.versatility/54);
    if(role==="tank") {
      // Unblocked magic hit. Scale stamina by the actual health/stamina ratio.
      const health=s.health*(1+change*delta.gain/s.stamina.effective);
      const reduction=(s.versatility_damage_taken_bonus+vers/2)/100;
      return health/(1-reduction);
    }
    if(!spell || !s.spell_haste || !s.spell_crit)return NaN;
    const haste=(1+s.spell_haste.value/100)*(100+ratingPercent((s.spell_haste.rating_normalized+change*delta.haste)/44))/(100+ratingPercent(s.spell_haste.rating_normalized/44));
    const crit=Math.min(100,s.spell_crit.value+rate(s.spell_crit,change*delta.crit,46));
    const power=s.spell_power+change*delta.gain;
    factors.push({power,haste,crit:crit/100,vers:(s.versatility_healing_done_bonus+vers)/100});
    return power*spell[1]*(1+crit/100)*(1+(s.versatility_healing_done_bonus+vers)/100)/Math.max(0.75,spell[2]/haste);
  };
  const before=evaluate(0), after=evaluate(1);
  if(!Number.isFinite(before+after) || !(before>0 && after>0))return;
  const simulate=(rates?:number[],cases?:MasteryCase[])=>role==="healer"&&holy!==null?[false,true].flatMap(group=>{
    const run=(i:number)=>healingTrial(spec,{...factors[i],echo:rates?.[i],mastery:cases?.[i]},group,holy);
    const base=run(0),swap=run(1);
    return base&&swap?[{base,swap}]:[];
  }):undefined;
  const mastery=s.mastery;
  let echo;
  if(role==="healer"&&spec===257&&holy&&mastery&&delta.mastery!==undefined&&Number.isSafeInteger(delta.mastery)){
    const rating=mastery.rating_normalized;
    const rates=[holyEchoRate(rating),holyEchoRate(rating+delta.mastery)];
    if(rates.every(Number.isFinite)&&Number.isFinite(mastery.value)&&Number.isFinite(mastery.rating_bonus)&&
      Math.abs(mastery.value-100*rates[0])<.001&&
      Math.abs(mastery.rating_bonus-100*(rates[0]-holyEchoRate(0)))<.001){
      echo={rating,trials:simulate(rates)};
    }
  }
  let sensitivity;
  if(role==="healer"&&spec!==257&&mastery&&delta.mastery!==undefined){
    const inputs={spec,rating:mastery.rating_normalized,bonus:mastery.rating_bonus,value:mastery.value,
      health:s.health,...(spec===256?{grace:profile.grace}:{})};
    const scenarios=masteryScenarios(inputs,delta.mastery);
    if(scenarios)sensitivity={inputs,runs:scenarios.map(pair=>simulate(undefined,pair))};
  }
  return {...(sensitivity?{sensitivity}:{}),before,after,percent:100*(after/before-1),spell:spell?.[0],trials:simulate(),...(echo?{echo}:{})};
}
