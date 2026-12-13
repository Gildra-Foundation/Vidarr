// Feed measurements from the old candidate precision to the current selector.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {join} from "node:path";
import {routeTarget} from "../lib/wow/gearFarm/itinerary.ts";
import {compareTankDamage} from "../lib/wow/gearFarm/tankComparison.ts";

const directory=process.argv[2];
assert(directory);
for(const spec of [268,581]){
  const read=prefix=>JSON.parse(readFileSync(join(directory,prefix+spec+".json")));
  const quick=read("quick"),confirmed=read("dev");
  assert.equal(quick.spec,String(spec));
  assert.equal(confirmed.spec,String(spec));
  const probes=quick.rows.filter(r=>r.eligible);
  assert.deepEqual(probes.map(r=>r.itemId).sort(),[159327,251135]);
  for(const row of probes){
    const target={...row,verification:"variant_verified",roleGain:{metric:"stamina",gain:row.gain}};
    assert(row.gain>0);
    assert.deepEqual(row.tank.map(t=>t.before.samples),[99,99,495]);
    assert(row.tank.every(t=>compareTankDamage(t).kind==="uncertain"));
    assert.equal(routeTarget(target),false);
    const measured=confirmed.rows.find(r=>r.itemId===row.itemId);
    assert.deepEqual(measured.tank.map(t=>t.before.samples),[749,749,3745]);
    assert.equal(routeTarget({...target,tank:measured.tank}),row.itemId===251135);
    if(row.itemId===159327)assert.equal(compareTankDamage(measured.tank[1]).kind,"higher");
  }
  console.log("PASS",spec,"short probes excluded, wrist confirmed, magic regression detected");
}
