// Read private local snapshots, write only readings and public equipment IDs.
import assert from "node:assert/strict";
import {execFileSync} from "node:child_process";
import {readFileSync,writeFileSync} from "node:fs";
import {join} from "node:path";
import {measureTanks} from "../lib/wow/gearFarm/tank.ts";
import {rankRoleTargets} from "../lib/wow/gearFarm/role.ts";
import {routeTarget,dungeonPriority} from "../lib/wow/gearFarm/itinerary.ts";
import {compareTankDamage} from "../lib/wow/gearFarm/tankComparison.ts";

const [inputs,out]=process.argv.slice(2);
assert(inputs&&out);
const read=name=>JSON.parse(readFileSync(join(inputs,name+".json")));
const endpoint=new URL(process.env.ROTATION_WORKER_URL);
const devIP=execFileSync("docker",["inspect","-f","{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}",
  "wowarcana-dev-simulation-1"],{encoding:"utf8"}).trim();
assert(devIP);
assert.equal(endpoint.href,"http://"+devIP+":8080/");
const results=[];
for(const id of [268,581]){
  const {options,armory,loadout,spec,full}=read("base"+id+"-input");
  const base=read("base"+id);
  const prior=base.activities.flatMap(a=>a.targets).filter(t=>t.tank?.length);
  assert.equal(armory.activeSpecializationId,id);
  assert.deepEqual(prior.map(t=>t.itemId).sort(),[159327,251135]);
  assert.equal(full,true);
  const progress=[];
  const executions=await measureTanks(options,armory,loadout,spec,full,AbortSignal.timeout(600000),p=>progress.push(p));
  const candidates=options.map(o=>o.target).filter(t=>t.roleGain).sort(rankRoleTargets);
  const measured=candidates.filter(t=>t.tank?.length);
  for(const t of prior){
    const old=measured.find(x=>x.itemId===t.itemId&&x.slotType===t.slotType);
    assert.deepEqual(old?.tank,t.tank);
  }
  assert.equal(executions,8);
  assert.deepEqual(progress.at(-1),{phase:"simulating",completed:8,total:8});
  assert.equal(measured.length,3);
  assert.deepEqual(candidates.filter(routeTarget).map(t=>t.itemId).sort(),[251135,251153]);
  assert.equal(candidates.find(t=>t.slotType==="FEET").itemId,251153);
  const activities=base.activities.map(a=>({...a,targets:options.filter(o=>o.activityId===a.id).map(o=>o.target)}));
  const priorities=dungeonPriority(activities);
  const feet=priorities.flatMap(p=>p.activity.targets.filter(t=>t.slotType==="FEET"&&routeTarget(t)));
  assert.deepEqual(feet.map(t=>t.itemId),[251153]);
  results.push({spec:id,executions,rows:candidates.map(t=>({
    itemId:t.itemId,slot:t.slotType,percent:t.roleGain.model.percent,gain:t.roleGain.gain,
    prior:prior.some(a=>a.itemId===t.itemId),eligible:routeTarget(t),tank:t.tank,comparisons:t.tank?.map(compareTankDamage)
  }))});
  console.log("PASS",id,executions,feet[0].itemId);
}
writeFileSync(join(out,"tank-alternatives.json"),JSON.stringify(results,null,2)+"\n");
