import {modelChange,type RoleProfile} from "../../lib/wow/gearFarm/roleModel";
import inputs from "./healer-mastery.json" with {type:"json"};
import profiles from "./healer-profiles.json" with {type:"json"};

export function masteryFixtures(spec:number){
  const first=profiles.find(r=>r.spec===spec)!;
  const {health,mastery,changes}=inputs.find(r=>r.spec===spec)!;
  const stats={...first.stats,health,mastery} as RoleProfile["stats"];
  return first.options.map(({item,old,slot,delta},i)=>{
    const gain={...delta,mastery:changes[i],metric:"intellect" as const};
    const model=modelChange({spec,stats,grace:spec===256},"healer",gain);
    return {itemId:item,currentItemId:old,slotType:slot,verification:"variant_verified" as const,roleGain:{...gain,model}};
  });
}
