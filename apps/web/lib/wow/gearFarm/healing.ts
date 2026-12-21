import {masteryMultiplier,validCase,type MasteryCase} from "./healingMastery";
// PvE effects from SimC 1210-01 2353129 spell_query. Cooldowns in seconds,
// costs in % base mana. Casting and effect IDs can differ.
type Spell={id:number;effect?:number;cost:number;cast:number;direct:number;cd?:number;charges?:number;
  critBonus?:number;splashCoefficient?:number;periodic?:[number,number,number];group?:boolean;shield?:number;urgent?:boolean};
export const healingBooks:Record<number,Spell[]>={
  1468:[{id:366155,cost:2.2,cast:0,direct:0,periodic:[.4275,2,12],cd:9,charges:2},
    {id:361469,effect:361509,cost:2.2,cast:2,direct:7.8}],
  270:[{id:115151,effect:119611,cost:1.8,cast:0,direct:0,periodic:[.19665,2,20],cd:9,charges:2},
    {id:124682,cost:3.6,cast:2,direct:0,periodic:[1.4352,1,6]},
    {id:116670,cost:3,cast:1.5,direct:2.58}],
  65:[{id:20473,effect:25914,cost:2,cast:0,direct:11.17,cd:6},
    {id:82326,cost:7,cast:2,direct:32.5,urgent:true},{id:19750,cost:.6,cast:1.5,direct:3.156}],
  105:[{id:774,cost:1.89,cast:0,direct:0,periodic:[.924,3,12]},
    {id:8936,cost:2.52,cast:1.5,direct:5.9,periodic:[.2475,2,6]}],
  264:[{id:61295,cost:1.52,cast:0,direct:6,periodic:[.797,3,18],cd:6},
    {id:8004,cost:4.4,cast:1.5,direct:11,urgent:true},{id:77472,cost:2.38,cast:2,direct:15.01}],
  256:[{id:194509,cost:5.4,cast:2,direct:5.75,cd:18,group:true},
    {id:17,cost:2.6,cast:0,direct:0,shield:4.638,cd:7.5},{id:2061,cost:3.6,cast:1.5,direct:6.82}],
  257:[{id:17,cost:3.1,cast:0,direct:0,shield:4.638,cd:7.5},
    {id:2061,cost:2.61,cast:1.5,direct:6.82,urgent:true},{id:2060,cost:2.28,cast:2.5,direct:9.72861}],
};
// Cast IDs and passive modifiers with independently reviewed PvE spell data.
export const holySpellIds=[596,2050,393870,1246517,1247131,1247166,1250562,1250565] as const;
export type HolyTalent=(typeof holySpellIds)[number];

function holyBook(talents:readonly HolyTalent[]) {
  const has=(id:HolyTalent)=>talents.includes(id);
  const [shield,flash,heal]=healingBooks[257];
  const book:Spell[]=[];
  if(has(2050)){
    const multiplier=has(1246517)?1.1:1;
    book.push({id:2050,cast:0,cd:60,cost:2.375,direct:21.4493*multiplier,urgent:true,
      critBonus:has(1250562) ? .1 : 0,splashCoefficient:has(1246517)?3.2174*multiplier:0});
  }
  book.push(shield);
  if(has(596))book.push({id:596,cast:2.5,cost:4.347*(has(1247131) ? .85 : 1),direct:5.78742,group:true});
  book.push({...flash,cost:flash.cost*(has(1247166) ? .85 : 1),direct:flash.direct*(has(393870)?1.15:1)},heal);
  return book;
}

type Factors={power:number;haste:number;crit:number;vers:number;echo?:number;mastery?:MasteryCase};
type Hot={perTick:number;interval:number;next:number;until:number};
type Patient={debt:number;atonement:number;absorb:number;expires:number;hots:Map<number,Hot>};

// SimC 2353129 residual_action::impact and DOT_ROLLING, spell 77489.
// Keep the original cadence and distribute all unspent healing over the
// next tick and two more. Fresh applications have just two ticks.
export function rollEcho(time:number,gross:number,active?:Hot):Hot {
  if(!active)return {next:time+2,until:time+4,interval:2,perTick:gross/2};
  const remaining=1+Math.round((active.until-active.next)/2);
  return {next:active.next,until:active.next+4,interval:2,perTick:(gross+remaining*active.perTick)/3};
}

// A cast, periodic tick and hit can land together even if accumulated
// floating-point intervals differ by a few picoseconds. Process them in the
// same order as an exact tie. Retain the original patient order at equal debt.
const clockTolerance = 1e-9;
const resourceTolerance = 1e-9;
const healthTolerance = 1e-7;

// A repeatable stress test, not a reconstruction of a raid log. All inputs
// except the caster stats are identical for the two loadouts. Deficits are
// unbounded work queues, so a failed heal cannot reduce the incoming load.
export function healingTrial(spec:number,stats:Factors,group:boolean,holy?:readonly HolyTalent[]) {
  if(holy&&spec!==257)return;
  const {echo,mastery}=stats;
  if(mastery!==undefined&&!validCase(spec,mastery))return;
  if(echo!==undefined&&(!holy||!Number.isFinite(echo)||echo<=0))return;
  const book=holy?holyBook(holy):healingBooks[spec];
  const serenity=holy?book.findIndex(s=>s.id===2050):-1;
  const criticalBonus=holy?.includes(1250565)?1.2:1;
  let splash=0;
  if(!book||![stats.power,stats.haste,stats.crit,stats.vers].every(Number.isFinite)||
    stats.power<=0||stats.haste<.5||stats.haste>5||stats.crit<0||stats.crit>1||stats.vers<0)return;
  const seconds=group?180:30;
  const patients:Patient[]=Array.from({length:group?5:1},()=>({debt:0,atonement:0,absorb:0,expires:0,hots:new Map()}));
  const recharge=book.map(()=>[] as number[]);
  const casts:Record<number,number>={};
  let mana=100,spent=0,healed=0,overheal=0,absorbed=0,incoming=0,periodic=0;
  let time=0,hit=0,ready=0;
  let pending:{at:number;spell:Spell;patient:Patient}|undefined;
  const scale=stats.power*(1+stats.vers);
  const modifier=(p:Patient)=>mastery?masteryMultiplier(mastery,p.debt,p.hots.size,p.atonement>time+clockTolerance):1;
  let gust=0;
  const heal=(p:Patient,raw:number)=>{
    raw*=modifier(p);
    const actual=Math.min(p.debt,raw);
    p.debt-=actual;healed+=actual;overheal+=raw-actual;
    return actual;
  };
  // The sensitivity run assumes immediate application, including overheal.
  // Shields and Echo ticks themselves never generate another Echo.
  const directHeal=(p:Patient,raw:number)=>{
    if(echo!==undefined&&raw>0)p.hots.set(77489,rollEcho(time,raw*echo,p.hots.get(77489)));
    return heal(p,raw);
  };
  const critFactor=(s:Spell)=>1+Math.min(1,stats.crit+(s.critBonus??0))*criticalBonus;
  const apply=(s:Spell,p:Patient)=>{
    const directCrit=critFactor(s);
    for(const target of s.group?patients:[p])directHeal(target,s.direct*scale*directCrit);
    // Ultimate Serenity's separate effect 1250581 hits up to four other
    // injured allies. Only the group scenario has additional targets.
    if(s.splashCoefficient)for(const other of patients){
      if(other!==p&&other.debt>healthTolerance)splash+=directHeal(other,s.splashCoefficient*scale*directCrit);
    }
    // Reduce an active cooldown when the cast finishes, never when it starts.
    if(serenity>=0&&(s.id===2061||(s.id===596&&holy?.includes(1246517)))){
      const cooldown=recharge[serenity];
      if(cooldown.length)cooldown[0]-=6;
    }
    if(s.shield){p.absorb=s.shield*scale*modifier(p);p.expires=time+15;}
    if(mastery?.key==="grace"){
      // Apply after impact. Radiance grants 60% of the usual 15 seconds.
      for(const target of s.group?patients:[p])target.atonement=time+(s.id===194509?9:15);
    }
    if(mastery?.key==="gust"&&(s.id===115151||s.id===124682)){
      // 191894 effect 1 plus 117907 effect 3, only on the primary target.
      gust+=heal(p,(.001+mastery.rate)*scale*(1+stats.crit));
    }
    if(s.periodic){
      const [coeff,period,duration]=s.periodic;
      const interval=period/stats.haste;
      const next=p.hots.get(s.id)?.next??time+interval;
      p.hots.set(s.id,{perTick:coeff*scale*(1+stats.crit),interval,next,until:time+duration});
    }
  };
  const tick=(now:number)=>{
    for(const p of patients){
      // Simultaneous final ticks see the same Harmony stacks regardless of
      // insertion order. Expire the effects before a cast landing at this time.
      for(const h of p.hots.values()){
        if(h.next<=now){periodic+=heal(p,h.perTick);h.next+=h.interval;}
        if(h.until<=now){
          const fraction=1-(h.next-h.until)/h.interval;
          periodic+=heal(p,h.perTick*Math.max(0,fraction));
        }
      }
      for(const [id,h] of p.hots)if(h.until<=now)p.hots.delete(id);
    }
  };
  while(time<seconds){
    const now=time+clockTolerance;
    if(hit<=now){
      for(const [i,p] of patients.entries()){
        const raw=group?(i===hit/2%5?24000:5000):32000;
        const blocked=p.expires>now?Math.min(raw,p.absorb):0;
        p.absorb-=blocked;absorbed+=blocked;incoming+=raw;p.debt+=raw-blocked;
      }
      hit+=2;
    }
    tick(now);
    if(pending&&pending.at<=now){apply(pending.spell,pending.patient);pending=undefined;}
    if(ready<=now){
      const targets=[...patients].sort((a,b)=>Math.abs(b.debt-a.debt)<=healthTolerance?0:b.debt-a.debt);
      ready=time+.25;
      for(const [index,s] of book.entries()){
        const queue=recharge[index];
        while(queue.length&&queue[0]<=now)queue.shift();
        if(queue.length>=(s.charges??1)||s.cost>mana+resourceTolerance||s.group&&!group)continue;
        if(s.id===596&&targets[1].debt<=healthTolerance)continue;
        // The same urgency threshold includes only the recoverable portion
        // of splash healing on the four secondary targets.
        const capacity=(s.splashCoefficient??0)*scale*critFactor(s);
        const secondary=capacity?targets.slice(1).reduce((sum,t)=>sum+Math.min(t.debt,capacity),0):0;
        const p=targets.find(t=>t.debt>healthTolerance&&(!s.urgent||t.debt+secondary>=30000-healthTolerance)&&
          (s.direct||!t.hots.has(s.id))&&(!s.shield||t.expires<=now||t.absorb<=healthTolerance));
        if(!p)continue;
        if(s.cd)queue.push((queue.at(-1)??time)+s.cd);
        casts[s.id]=(casts[s.id]??0)+1;
        spent+=s.cost;mana=Math.max(0,mana-s.cost);
        ready=time+Math.max(.75,1.5/stats.haste,s.cast/stats.haste);
        if(s.cast)pending={at:time+s.cast/stats.haste,spell:s,patient:p};
        else apply(s,p);
        break;
      }
    }
    let next=Math.min(ready,hit,pending?.at??seconds,seconds);
    for(const p of patients)for(const h of p.hots.values())next=Math.min(next,h.next,h.until);
    if(seconds-next<=clockTolerance)next=seconds;
    if(!(next>time))throw new Error("invalid_healing_event");
    mana=Math.min(100,mana+(next-time)*.5);
    time=next;
  }
  // Accept a cast or tick that lands exactly at the encounter boundary.
  tick(seconds+clockTolerance);
  if(pending&&Math.abs(pending.at-seconds)<=clockTolerance)apply(pending.spell,pending.patient);
  const deficit=patients.reduce((sum,p)=>sum+p.debt,0);
  return {...(mastery?{mastery,gust}:{}),...(holy?{holyTalents:holy,splash}:{}),...(echo!==undefined?{echo}:{}),seconds,targets:patients.length,casts,spent,mana,healed,overheal,absorbed,periodic,incoming,deficit,hps:(healed+absorbed)/seconds};
}
