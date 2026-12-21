import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { confirmFarmImprovements } from "../lib/wow/gearFarm/confirmation.ts";
import { confirmedFarmActivities, isConfirmedFarmUpgrade } from "../lib/wow/gearFarm/recommendations.ts";
import { farmCandidate, sourceTargets, sortFarmActivities } from "../lib/wow/gearFarm/planner.ts";
import { independentlyMatchesStats } from "../lib/wow/gearFarm/rewards.ts";
// Synthetic exact rewards exercise selection/uncertainty, never live loot claims.
const engine = "SimulationCraft farm-regression";
const activity = { id: "dungeon", name: "Synthetic dungeon", access: "level_condition_met", targets: [] };
const context = { classId: 1, specId: 72, characterLevel: 81, raceId: 10, faction: "HORDE", anchorItemClassId: -1, anchorItemSubclassId: -1,
  season: { id: "midnight-season-2", patch: "12.1", expansionId: 11, sourceUrl: "https://example.invalid", activityNames: [activity.name] } };
const entity = { id: "proc", externalId: 999001, name: "Synthetic proc", payload: {}, tooltip: { blocks: [
  { type: "item_registry", class_id: 4, subclass_id: 0, inventory_type: "TRINKET" },
  { type: "item_requirements", class_mask: "-1", race_mask_0: "-1", race_mask_1: "-1", required_level: 78 },
  { type: "item_variants", entries: [{ key: "base", item_level: 139, context_id: 17, bonus_list_ids: [100], modifiers: [], stats: [] }] },
] } };
const source = { id: 1, name: "Synthetic boss", location: activity.name };
const discovered = sourceTargets({ loot: [{ entity, encounterId: 1, encounterName: source.name, difficultyMask: -1 }], activity,
  equipment: [{ slotType: "TRINKET_1", itemId: 99, itemLevel: 200 }], loadout: [], context });
assert.equal(discovered.length, 1, "Proc-only lower-level trinkets must reach exact reward checks");
assert.equal(discovered[0].verification, "scaling_unverified");
const metadata = { itemClassId: 4, itemSubclassId: 0, inventoryType: 12, itemLevel: 139, quality: 3, stats: {} };
assert(independentlyMatchesStats(entity, metadata));
assert(!independentlyMatchesStats(entity, { ...metadata, stats: { strength: 1 } }));
const missingStats = structuredClone(entity); delete missingStats.tooltip.blocks[2].entries[0].stats;
assert(!independentlyMatchesStats(missingStats, metadata), "Missing stats are not statless proof");
const unknownAllocation = structuredClone(entity); unknownAllocation.tooltip.blocks[2].entries[0].stats = [{ type: 32, value: 10 }];
assert(!independentlyMatchesStats(unknownAllocation, metadata));
function option(index, itemLevel = 139) {
  const candidate = farmCandidate(entity, { ...context, slotType: "TRINKET_1", currentItemLevel: 200 }, source, []);
  assert(candidate); candidate.itemId = 999001 + index; candidate.itemLevel = itemLevel;
  candidate.variants = [{ key: `exact-${index}`, itemLevel, bonusIds: [100], contextId: 17, modifiers: [], resolution: { engine, requiredLevel: 78, stats: {} } }];
  return { activityId: activity.id, candidate, variantKey: `exact-${index}`,
    target: { ...discovered[0], itemId: candidate.itemId, itemLevel, requiredLevel: 78, verification: "variant_verified" } };
}
const measurement = dps => ({ dps, dpsError: 10, confidence: 95, iterations: 750, engine });
const input = { activities: [activity], equipment: { equipped_items: [{ item: { id: 99 }, slot: { type: "TRINKET_1" } }] },
  loadout: [{ itemId: 99, slotType: "TRINKET_1", inventoryType: 12, itemSubclassId: 0 }], specId: 72, characterLevel: 81, signal: AbortSignal.timeout(30_000) };
const options = Array.from({ length: 30 }, (_, i) => option(i, i === 29 ? 100 : 250));
let calls = 0;
const simulate = async prepared => {
  calls++; assert(prepared.changes.length <= 1);
  const id = prepared.changes[0]?.itemId;
  return measurement(id === undefined ? 10000 : id === 999030 ? 11000 : id === 999002 ? 10001 : 9900);
};
const result = await confirmFarmImprovements({ ...input, options, simulate });
assert.equal(calls, 31, "The best item beyond the old 24-item cap must be checked");
assert.equal(result.searchLimited, false); assert.equal(result.baselineDps, 10000);
assert.deepEqual(options.filter(o => isConfirmedFarmUpgrade(o.target)).map(o => o.target.itemId), [999030]);
assert.equal(options[1].target.verification, "not_upgrade", "Positive noise is not an upgrade");
assert.equal(input.equipment.equipped_items[0].item.id, 99);
const bounded = await confirmFarmImprovements({ ...input, options: Array.from({ length: 30 }, (_, i) => option(i)), simulate, limit: 24 });
assert.equal(bounded.searchLimited, true);
await assert.rejects(confirmFarmImprovements({ ...input, options: [option(1)], simulate, limit: NaN }), /invalid_simulation_limit/);
for (const field of [{ dps: 0 }, { dps: -1 }, { dps: Infinity }, { iterations: 0 }, { iterations: 1.5 }, { dpsError: -1 }, { confidence: 90 }]) {
  await assert.rejects(confirmFarmImprovements({ ...input, options: [option(1)], simulate: async () => ({ ...measurement(10000), ...field }) }), /invalid_simulation_result/);
  let stage = 0;
  await assert.rejects(confirmFarmImprovements({ ...input, options: [option(1)], simulate: async () => ({ ...measurement(11000), ...(stage++ ? field : {}) }) }), /invalid_simulation_result/);
}
const good = options[29].target;
for (const bad of [{ verification: "item_level" }, { verification: "variant_verified" }, { verification: "scaling_unverified" }, { verification: "not_upgrade" },
  { deltaDps: -1 }, { deltaPercent: 0 }, { deltaPercent: NaN }, { marginPercent: undefined }, { marginPercent: -1 }, { marginPercent: good.deltaPercent }, { marginPercent: Infinity }]) assert(!isConfirmedFarmUpgrade({ ...good, ...bad }));
const activities = [{ ...activity, targets: options.map(o => o.target) }, { ...activity, id: "unknown-access", access: "unlock_unverified", targets: [good] },
  { ...activity, id: "bad", targets: [{ ...good, verification: "item_level" }] }];
const recommended = confirmedFarmActivities(activities);
assert.equal(recommended.length, 1); assert.deepEqual(recommended[0].targets, [good]);
assert.equal(activities[0].targets.length, 30, "Keep non-upgrade evidence for coverage");
assert.equal(sortFarmActivities([activities[2], activities[0]])[0].id, activity.id);
// Optional replay: genuine offline SimC measurements from public reference and
// artificial controls. This is not proof that these are obtainable farm drops.
if (process.env.GILDRA_FARM_EFFECTS_REPORT) {
  const report = JSON.parse(readFileSync(process.env.GILDRA_FARM_EFFECTS_REPORT, "utf8")); assert.equal(report.status, "verified");
  for (const control of ["active-stat-control", "passive-stat-control"]) {
    const replacement = option(50); replacement.candidate.variants[0].resolution.engine = report.engine;
    const confirmed = await confirmFarmImprovements({ ...input, options: [replacement], simulate: async prepared => report.measurements[prepared.changes.length ? "native" : control] });
    assert.equal(confirmed.engine, report.engine); assert(isConfirmedFarmUpgrade(replacement.target), `${control}: effect earns a significant upgrade`);
  }
}
console.log(JSON.stringify({ status: "passed", checks: ["proc-only candidates", "explicit statless proof", "all 30 rewards checked", "lower-ilvl winner", "noise/downgrade excluded", "partial budgets", "invalid measurements", "access and recommendation gates", "coverage evidence retained"], realEffectsReplay: Boolean(process.env.GILDRA_FARM_EFFECTS_REPORT) }));

const { measureFarmSets, rankFarmSet, prepareFarmSet, farmSetCost } = await import("../lib/wow/gearFarm/loadouts.ts");
const left = option(1), right = option(2);
right.activityId="raid";
right.candidate.slotType=right.target.slotType="TRINKET_2";
for(const o of [left,right]) Object.assign(o.target,{verification:"simulated",deltaDps:100,deltaPercent:1,marginPercent:0.1});
const setsInput = { ...input, equipment:{equipped_items:[...input.equipment.equipped_items,{item:{id:98},slot:{type:"TRINKET_2"}}]},
  loadout:[...input.loadout,{...input.loadout[0],itemId:98,slotType:"TRINKET_2"}], settings:{objective:"dps"},
  baseline:measurement(10000),options:[left,right],progress(){},simulate:async p=>measurement(p.changes.length===2?10150:10100) };
const both=await measureFarmSets(setsInput);
assert.equal(both.winner.plan.deltaDps,150,"Do not add two independent +100 measurements");
assert.equal(both.winner.plan.route.length,2);
const efficient=await measureFarmSets({...setsInput,settings:{objective:"efficient"}});
assert.equal(efficient.winner.plan.route.length,1);
assert(rankFarmSet(efficient.winner.plan,both.winner.plan,"efficient")<0);
assert.throws(()=>prepareFarmSet({...setsInput,settings:{selectedSlots:["TRINKET_1"]}},[left,right]),/slot_locked/);
const lot = {auctionId:5,quantity:1,costCopper:15000,candidate:right.candidate,variantKey:right.variantKey};
const mix={sources:"combined",budgetGold:2};
assert.equal(farmSetCost([left,{...right,offer:lot}],mix),15000);
assert.throws(()=>farmSetCost([{...right,offer:lot}],{...mix,budgetGold:1}),/over_budget/);
assert.throws(()=>farmSetCost([{...right,offer:lot}],{}),/market_disabled/);
assert.throws(()=>farmSetCost([{...right,offer:lot},{...right,offer:lot}],mix),/invalid_auction_selection/);
console.log("PASS confirmed sets, route efficiency, locked slots, budget and duplicate lot rejection");
const emptySlot = sourceTargets({loot:[{entity,encounterId:1,encounterName:source.name,difficultyMask:-1}],activity,
  equipment:[{slotType:"TRINKET_2",itemId:0,itemLevel:0}],loadout:[],context,selectedSlots:["TRINKET_2"]});
assert.equal(emptySlot.length,1);
assert.equal(emptySlot[0].currentItem,undefined);
assert.equal(emptySlot[0].currentItemId,0);
console.log("PASS empty slot without a fabricated equipped item");
assert.equal(both.alternatives.fast.route.length,1);
assert.equal(both.alternatives.dps.deltaDps,150);
const chest=await measureFarmSets({...setsInput,settings:{vault:true}});
assert.equal(chest.winner.plan.items.length,1);
const tier=[left,right].map(o=>({...o,target:{...o.target,deltaDps:-50,verification:"not_upgrade"}}));
const pair=await measureFarmSets({...setsInput,options:tier,simulate:async p=>measurement(p.changes.length===2?10200:9950)});
assert.equal(pair.winner.plan.deltaDps,200);
const paid=await measureFarmSets({...setsInput,settings:{...mix,objective:"dps"},options:[left,{...right,offer:lot}]});
assert.equal(paid.alternatives.cheap.costCopper,0);
assert.equal(paid.alternatives.dps.costCopper,15000);
console.log("PASS interacting weak singles, one vault pick, cheap/fast/max loadouts");

// Every individual swap loses DPS. Only a late pair is a clear upgrade.
const lateOptions=Array.from({length:34},(_,i)=>{
  const o=option(100+i);
  if(i>=17)o.candidate.slotType=o.target.slotType="TRINKET_2";
  o.measurement=measurement(9900);
  Object.assign(o.target,{verification:"not_upgrade",deltaDps:-100});
  return o;
});
for(const mode of ["quick","full"]){
  const seen=new Map();
  const page=async(depth,opts=lateOptions)=>measureFarmSets({...setsInput,options:opts,scanProfile:"scan-"+mode,
    settings:{mode,objective:"dps",depth},simulate:async p=>{
      assert.equal(p.changes.length,2);
      const key=p.changes.map(c=>c.itemId).sort().join("/");
      if(!seen.has(key))seen.set(key,seen.size===270?12500:seen.size===0?10200:9800);
      return measurement(seen.get(key));
    }});
  let depth=0,previous=0;
  for(;;){
    const row=await page(depth,depth%2?[...lateOptions].reverse():lateOptions);
    assert.equal(row.checked,seen.size);
    assert(row.checked>previous);
    assert(row.checked-previous<=(mode==="full"?64:16));
    assert.equal(row.winner.plan.deltaDps,seen.size>270?2500:200);
    previous=row.checked;
    row.save(row.finalists);
    if(!row.limited)break;
    assert(++depth<25);
  }
  assert.equal(seen.size,289);
  const done=await page(depth+1);
  assert(!done.limited);
  assert.equal(done.checked,289);
  assert.equal(done.winner.plan.deltaDps,2500);
  const narrowed=await page(depth+2,[lateOptions[0],lateOptions[20]]);
  assert.equal(narrowed.checked,1);
  assert(!narrowed.limited);
  console.log("PASS",mode,depth+1,"pages, 289 pairs, late winner, carry-over, reordered inputs and changed pool");
}

// Both top solo items lose to a proc pair that includes a lower ranked drop.
const procOptions=structuredClone(lateOptions);
for(const [i,o] of procOptions.entries()) {
  o.target.deltaDps=-1-i;
  o.measurement=measurement(9999-i);
}
const procIDs=[procOptions[0],procOptions[18]].map(x=>x.candidate.itemId);
const procRun=await measureFarmSets({...setsInput,options:procOptions,settings:{mode:"quick",objective:"dps"},
  simulate:async p=>measurement(procIDs.every(id=>p.changes.some(c=>c.itemId===id))?10500:9900)});
assert.equal(procRun.winner.plan.deltaDps,500);
assert(procRun.simulations<=16);

const {verifyFinalists}=await import("../lib/wow/gearFarm/finalists.ts");
const base100={...measurement(10000),iterations:100};
const prepared=new WeakMap([[base100,{changes:[]}]]);
for(const row of both.plans) prepared.set(row.measurement,{changes:row.options});
const checked=await verifyFinalists(both.plans,setsInput.settings,base100,prepared,
  async p=>measurement(p.changes.length===2?9900:10000),input.signal);
assert(checked.pool.every(p=>p.measurement.iterations===750 && p.plan.deltaDps<=0));
assert.equal(checked.baseline.iterations,750);
await assert.rejects(verifyFinalists(both.plans,setsInput.settings,base100,prepared,
  async()=>base100,input.signal),/invalid_simulation_result/);

const marginal=structuredClone(lateOptions);
for(const o of marginal) Object.assign(o.target,{deltaDps:1,deltaPercent:0.01,marginPercent:0.1});
const combined=await measureFarmSets({...setsInput,options:marginal,settings:{mode:"quick",objective:"dps"},
  simulate:async p=>measurement(p.changes.length===2?10125:10001)});
assert.equal(combined.winner.plan.deltaDps,125);
assert(marginal.every(o=>o.target.verification==="not_upgrade"));

// A single visit has the same cost for all rows, so every quick objective
// chooses the first row. The wider set must survive for an independent run.
const closeRows=[10150,10149,10148,10147,10010].map((dps,i)=>{
  const row=structuredClone(both.winner);
  if(i!==3)row.options.pop();
  Object.assign(row.plan,{dps,deltaDps:dps-10000,deltaPercent:(dps-10000)/100,marginPercent:0.1,route:["dungeon"]});
  Object.assign(row.measurement,{iterations:100,dps,dpsError:10});
  prepared.set(row.measurement,{changes:row.options,index:i});
  return row;
});
const retested=[];
const noisy=await verifyFinalists(closeRows,setsInput.settings,base100,prepared,async p=>{
  if(!p.changes.length)return measurement(10000);
  retested.push(p.index);
  return measurement(p.index===3?10300:10100);
},input.signal);
assert.deepEqual(retested.sort(),[0,1,3]);
assert.equal(Math.max(...noisy.pool.map(row=>row.plan.dps)),10300);
assert.ok(noisy.pool.every(row=>row.measurement.iterations===750));

// A trinket swap wins only alongside a third replacement. Scoring standalone
// pairs or inferring the second slot from the first would miss this case.
const ordered=[left,right,left,right,left].map(o=>structuredClone(o));
for(const [i,o] of ordered.entries()){
  o.candidate.slotType=o.target.slotType=["TRINKET_1","TRINKET_2","TRINKET_2","TRINKET_1","HEAD"][i];
  o.target.deltaDps=100-i;
}
const helm=ordered[4];
helm.candidate.itemId=helm.target.itemId=999012;
helm.candidate.inventoryType=1;
helm.candidate.itemSubclassId=4;
const head={itemId:97,slotType:"HEAD",inventoryType:1,itemSubclassId:4};
const mirrorRun=await measureFarmSets({...setsInput,options:ordered,loadout:[...setsInput.loadout,head],
  equipment:{equipped_items:[...setsInput.equipment.equipped_items,{item:{id:97},slot:{type:"HEAD"}}]},
  simulate:async p=>measurement(p.changes.length===3&&p.changes.some(c=>c.slot==="trinket1"&&c.itemId===right.candidate.itemId)?10700:10100)});
assert.equal(mirrorRun.winner.plan.dps,10700);
assert.ok(mirrorRun.simulations<=16);
