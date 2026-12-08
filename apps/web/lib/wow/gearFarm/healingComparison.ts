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

export function healingComparison(trials?:Trials) {
  if(trials?.length!==2)return "unknown";
  const changes=[];
  for(const [targets,seconds,incoming] of [[1,30,480000],[5,180,3960000]]){
    const t=trials.find(x=>x.base.targets===targets);
    if(!t||![t.base,t.swap].every(x=>x.targets===targets&&x.seconds===seconds&&valid(x,incoming)))return "unknown";
    changes.push(t.swap.hps-t.base.hps);
  }
  const [single,party]=changes;
  if(single < -epsilon)return party < -epsilon?"both":"single";
  if(party < -epsilon)return "party";
  return Math.max(single,party)>epsilon?"gain":"flat";
}
