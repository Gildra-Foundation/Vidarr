// Fixed measurements from GE03.34. Keep this regression runnable without a private armory.
import assert from "node:assert/strict";
import {verifySelection} from "./qa-combat-selection.mjs";

const samples={
  "auction-candidate":[[34131.266469,336.938037],[34663.174754,320.684305],[34601.779860,300.661737]],
  "auction-finalist":[[33893.379077,114.337400],[34906.687750,125.328941],[35114.343027,122.049342]],
};
const candidates=[[240918,240892],[240914,240906]].map(gemIds=>({
  gearChanges:[{slot:"neck",itemId:268265,bonusIds:[13335,13848,13987],gemIds}],
}));
async function run({precision,gearChanges}){
  const index=gearChanges?candidates.findIndex(row=>row.gearChanges===gearChanges)+1:0;
  if(gearChanges)assert.ok(index>0);
  const [dpsMean,dpsError]=samples[precision][index];
  return {dps:Math.round(dpsMean),dpsMean,dpsError,confidence:95,engine:"SimulationCraft GE03.34",
    iterations:precision==="auction-candidate"?100:750};
}
await verifySelection({base:{},candidates,run});
// A stale candidate response must not be accepted as a final measurement.
await assert.rejects(verifySelection({base:{},candidates,run:input=>run({...input,precision:"auction-candidate"})}),
  /invalid_finalist_precision/);
