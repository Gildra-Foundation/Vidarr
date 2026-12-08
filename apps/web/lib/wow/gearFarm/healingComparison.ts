import {holySpellIds} from "./healing";
import type {modelChange} from "./roleModel";

type Trials=NonNullable<ReturnType<typeof modelChange>>["trials"];
type Reading=NonNullable<Trials>[number]["base"];

// These are deterministic stress tests. Only tolerate floating-point noise.
const epsilon=1e-6;
function valid(x:Reading,incoming:number) {
  return x.incoming===incoming&&[x.healed,x.absorbed,x.deficit,x.hps,x.mana].every(n=>Number.isFinite(n)&&n>=0)&&
    x.mana<=100&&Math.abs(x.healed+x.absorbed+x.deficit-incoming)<=epsilon&&
    Math.abs((x.healed+x.absorbed)/x.seconds-x.hps)<=epsilon;
}

function sameTalents(x:Reading,talents:Reading["holyTalents"]) {
  if(!talents)return x.holyTalents===undefined&&x.splash===undefined&&!x.casts?.[2050]&&!x.casts?.[596];
  if(!Array.isArray(x.holyTalents)||x.holyTalents.length!==talents.length||
      !x.holyTalents.every((id,i)=>id===talents[i]))return false;
  if(typeof x.splash!=="number"||!Number.isFinite(x.splash)||x.splash<0||x.splash>x.healed)return false;
  if(!x.casts||Object.entries(x.casts).some(([id,count])=>
    !["17","2050","2060","2061","596"].includes(id)||!Number.isInteger(count)||count<=0))return false;
  if(x.casts[2050]&&!talents.includes(2050))return false;
  if(x.casts[596]&&(x.targets!==5||!talents.includes(596)))return false;
  return !x.splash||x.targets===5&&talents.includes(1246517)&&!!x.casts[2050];
}

export function healingComparison(trials?:Trials) {
  if(trials?.length!==2)return "unknown";
  const talents=trials[0].base.holyTalents;
  if(talents!==undefined&&(!Array.isArray(talents)||
    holySpellIds.filter(id=>talents.includes(id)).join()!==talents.join()||
    talents.some(id=>!holySpellIds.includes(id))))return "unknown";
  const changes=[];
  for(const [targets,seconds,incoming] of [[1,30,480000],[5,180,3960000]]){
    const t=trials.find(x=>x.base.targets===targets);
    if(!t||![t.base,t.swap].every(x=>x.targets===targets&&x.seconds===seconds&&
      valid(x,incoming)&&sameTalents(x,talents)))return "unknown";
    changes.push(t.swap.hps-t.base.hps);
  }
  const [single,party]=changes;
  if(single < -epsilon)return party < -epsilon?"both":"single";
  if(party < -epsilon)return "party";
  return Math.max(single,party)>epsilon?"gain":"flat";
}
