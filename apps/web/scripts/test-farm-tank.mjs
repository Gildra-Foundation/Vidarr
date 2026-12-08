import assert from "node:assert/strict";
import {tankReading} from "../lib/wow/gearFarm/tank.ts";
const row={engine:"SimulationCraft 1210-01 · 18428cd",fightLengthSeconds:120,iterations:750,
  tank:{profile:"magic",samples:749,dtps:22000,healing:8170,absorption:4800,deaths:0}};
assert.equal(tankReading(row,"magic",750).dtps,22000);
for(const change of [{profile:"melee"},{deaths:750},{dtps:NaN},{samples:750},{absorption:-1},{healing:undefined}])
  assert.throws(()=>tankReading({...row,tank:{...row.tank,...change}},"magic",750));
assert.throws(()=>tankReading(row,"magic",750,"SimulationCraft other"));
assert.throws(()=>tankReading(row,"magic",100));
assert.throws(()=>tankReading({...row,fightLengthSeconds:60},"magic",750));
console.log("PASS reject incompatible duration, sample count, profile, engine and tank measurements");
