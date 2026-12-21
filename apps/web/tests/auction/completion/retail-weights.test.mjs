import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { gearNumbers } from "../../../lib/wow/auctionGearCore.ts";
import { directRatingHint } from "../../../lib/wow/auctionEnhancementCatalog.ts";
import { talentSpecThemes } from "../../../lib/talentSpecThemes.ts";
import { auctionWeightEstimator, orderWeightedOffers } from "../../../lib/wow/auctionGearWeights.ts";
import { nativeGearSimulationMeasurement } from "../../../lib/wow/gearSimulation.ts";
import { assembleAuctionGear, searchAuctionGearOptions } from "../../../lib/wow/auctionGearPlanner.ts";

const themes = talentSpecThemes.filter(t => ["melee","ranged"].includes(t.role));
const engine = "SimulationCraft 1210-01 · 18428cd";
const slots = ["WRIST","CHEST","WAIST"];
const axes = ["crit_rating","haste_rating","mastery_rating","versatility_rating"];
const measurement = dps => ({ dps, engine, iterations:100, confidence:95, dpsError:0 });
function fixture(spec, primary, slopes, choices) {
  const stats = v => Object.fromEntries(["stragiint", ...axes].map((key,i) => [key,100+v[i]]));
  const equipped = new Map(slots.map(slot => [slot,{stats:stats([0,0,0,0,0])}]));
  const options = choices.map((v,i) => ({
    id:String(i+1), auctionId:i+1, quantity:1, costCopper:100, variantKey:"base",
    candidate:{itemId:1000+i, eligible:true, slotType:slots[i>>1], itemClassId:4, itemSubclassId:4,
      inventoryType:[9,5,6][i>>1], constraints:{}, compatibility:{specId:spec.specId},
      variants:[{key:"base",bonusIds:[],contextId:0,itemLevel:250,resolution:{
        nativeNoItemEffects:true,engine,stats:stats(v),enhancements:{status:"verified",socketCount:0}}}]}
  }));
  const auctionWeightsV1={spec:spec.slug,primary,step:150,slopes};
  return {options,weightContext:{spec:spec.slug,equipped},auctionWeightsV1};
}

test("directional weights, cap, extrapolation, value, unsupported and missing data",()=>{
  assert.equal(themes.length,26);
  assert.equal(new Set(themes.map(t=>t.classId)).size,13);
  for(const spec of themes) {
    const primary = [1,2,6].includes(spec.classId) ? "strength" :
      [3,4,10].includes(spec.classId) || [103,263,577].includes(spec.specId) ? "agility" : "intellect";
    const slopes = {[primary]:[1,1],crit_rating:[4,0],haste_rating:[2,1],mastery_rating:[0,0],versatility_rating:[2,2]};
    const {options,weightContext,auctionWeightsV1}=fixture(spec,primary,slopes,
      [[10,10,0,0,0],[0,-10,0,0,0],[0,0,300,0,0],[0,0,0,0,20]]);
    const wire={...measurement(1000),dpsMean:1000,auctionWeightsV1};
    const base=nativeGearSimulationMeasurement(wire);
    const estimate=auctionWeightEstimator(base,weightContext);
    assert.deepEqual(options.map(estimate),[1010,960,1150,1040]);
    assert.equal(auctionWeightEstimator(base,{...weightContext,spec:"unrelated"}),undefined);
    assert.equal(auctionWeightEstimator(measurement(1000),weightContext),undefined);
    assert.equal(nativeGearSimulationMeasurement({...wire,auctionWeightsV1:{...auctionWeightsV1,slopes:{}}}).auctionWeightsV1,undefined);
    options[2].costCopper=10000;
    options[1].candidate.variants[0].resolution.effects=["proc"];
    assert.deepEqual(orderWeightedOffers(options,estimate,1000,"value").map(o=>o.id),["4","2","1","3"]);
    assert.equal(estimate(options[1]),undefined);
    options[0].candidate.variants[0].resolution.engine="other";
    assert.equal(estimate(options[0]),undefined);
  }
});

const pairIndices=axes.flatMap((left,i)=>axes.slice(i+1).map((right,j)=>[i+1,i+j+2,left+"+"+right]));

test("all 26 DPS specs net swaps before applying directional weights and pair corrections",()=>{
  for(const spec of themes) {
    const primary = [1,2,6].includes(spec.classId) ? "strength" :
      [3,4,10].includes(spec.classId) || [103,263,577].includes(spec.specId) ? "agility" : "intellect";
    const slopes=Object.fromEntries([primary,...axes].map(key=>[key,[5,2]]));
    for(const [i,j,key] of pairIndices) {
      const move=(a,b)=>[0,1,2,3,4].map(k=>k===i?a:k===j?b:0);
      const {options,weightContext,auctionWeightsV1}=fixture(spec,primary,slopes,
        [move(75,0),move(75,75),move(0,75),move(-75,0),move(150,0),move(0,-75)]);
      auctionWeightsV1.pairResiduals=Object.fromEntries(pairIndices.map(([, ,name])=>[name,name===key?60:0]));
      const estimate=auctionWeightEstimator({...measurement(1000),auctionWeightsV1},weightContext);
      assert.equal(estimate(options[1]),1330);
      assert.equal(estimate([options[0],options[2]]),1330);
      assert.equal(estimate([options[2],options[0]]),1330);
      assert.equal(estimate([options[0],options[3]]),1000);
      assert.equal(estimate([options[0],options[4]]),1300);
      assert.equal(estimate([options[1],options[5]]),1150);
      assert.equal(estimate([options[0],options[1]]),undefined);
      auctionWeightsV1.pairResiduals[key]=NaN;
      assert.equal(auctionWeightEstimator({...measurement(1000),auctionWeightsV1},weightContext)(options[1]),1300);
    }
  }
});

function verifyPairs(spec,data,slopes) {
  const [,base,scores]=data.probes;
  const [,control,pairs]=data.combined;
  assert.equal(control,base);
  assert.equal(pairs.length,12);
  const pairResiduals=Object.fromEntries(pairIndices.map(([i,j,key],n)=>
    [key,pairs[n]-scores[2*i+1]-scores[2*j+1]+base]));
  const errors=[];
  for(const [n,[i,j,key]] of pairIndices.entries()){
    const move=(a,b)=>[0,1,2,3,4].map(k=>k===i?a:k===j?b:0);
    const {options,weightContext,auctionWeightsV1}=fixture(spec,data.axes[0],slopes,
      [move(150,0),move(150,150),move(0,150),move(75,75)]);
    const plain=auctionWeightEstimator({...measurement(base),auctionWeightsV1},weightContext);
    const joint=auctionWeightEstimator({...measurement(base),auctionWeightsV1:{...auctionWeightsV1,pairResiduals}},weightContext);
    assert.ok(Math.abs(joint(options[1])-pairs[n])<1e-6);
    assert.ok(Math.abs(joint([options[0],options[2]])-pairs[n])<1e-6);
    const actual=pairs[n+6];
    errors.push({key,linear:100*Math.abs(plain(options[3])-actual)/base,joint:100*Math.abs(joint(options[3])-actual)/base});
  }
  return {errors,pairResiduals};
}

test("a joint haste/mastery gain moves a two-slot pair first and resumes with frozen order",async()=>{
  const spec=themes.find(t=>t.specId===72);
  const slopes=Object.fromEntries(["strength",...axes].map(key=>[key,[1,1]]));
  const {options,weightContext,auctionWeightsV1}=fixture(spec,"strength",slopes,
    [[0,100,0,0,0],[0,0,75,0,0],[0,0,0,0,100],[0,0,0,75,0]]);
  auctionWeightsV1.pairResiduals=Object.fromEntries(pairIndices.map(([, ,key])=>[key,key==="haste_rating+mastery_rating"?200:0]));
  const calls=[];
  const input={options,weightContext,baseline:{...measurement(1000),auctionWeightsV1},searchId:"two",loadout:[],
    selectedSlots:slots.slice(0,2),specId:72,budgetCopper:200,objective:"dps",signal:new AbortController().signal,
    market:{sourceUpdatedAt:new Date().toISOString()},simulate:async items=>{
      const key=items.map(o=>o.id).sort().join("");
      calls.push(key);
      return measurement(key==="13"?1600:1010);
    }};
  const first=await assembleAuctionGear({...input,maxNewSimulations:1});
  assert.equal(calls[0],"24");
  assert.equal(first.result.comparison.candidateDps,1010);
  const full=await assembleAuctionGear({...input,weightContext:undefined,checkpoint:structuredClone(first.checkpoint)});
  assert.equal(full.result.comparison.candidateDps,1600);
  assert.equal(new Set(calls).size,8);
  assert.equal(full.result.exhaustiveComplete,true);
});

async function verify(spec, data) {
  const [seconds,base,scores]=data.probes;
  const slopes=Object.fromEntries(data.axes.map((key,i)=>[key,[(base-scores[i*2])/150,(scores[i*2+1]-base)/150]]));
  const {options,weightContext,auctionWeightsV1}=fixture(spec,data.axes[0],slopes,data.choices);
  const combined=data.combined && verifyPairs(spec,data,slopes);
  if(combined) auctionWeightsV1.pairResiduals=combined.pairResiduals;
  const values=[base,...data.full[2]];
  const index = selection => selection.reduce((n,o)=>n+(1+(Number(o.id)-1)%2)*3**(2-slots.indexOf(o.candidate.slotType)),0);
  const baseline={...measurement(base),auctionWeightsV1};
  const input={options,weightContext,baseline,searchId:spec.slug,loadout:[],selectedSlots:slots,specId:spec.specId,
    budgetCopper:300,objective:"dps",signal:new AbortController().signal,market:{sourceUpdatedAt:new Date().toISOString()},
    simulate:async selection=>measurement(values[index(selection)])};
  const search=await searchAuctionGearOptions({...input,maxNewSimulations:1,statPriority:true});
  assert.equal(search.result.baseline.auctionWeightsV1,undefined);
  assert.equal(new Set(search.checkpoint.optionOrder).size,6);
  const resumed=await searchAuctionGearOptions({...input,checkpoint:structuredClone(search.checkpoint)});
  assert.equal(resumed.result.pendingItems,0);
  const quick=await assembleAuctionGear({...input,maxNewSimulations:1});
  const old=await assembleAuctionGear({...input,baseline:measurement(base),maxNewSimulations:1});
  const dual=await assembleAuctionGear({...input,maxNewSimulations:2});
  const oldDual=await assembleAuctionGear({...input,baseline:measurement(base),maxNewSimulations:2});
  const batch=await assembleAuctionGear({...input,maxNewSimulations:8});
  const full=await assembleAuctionGear({...input,checkpoint:structuredClone(quick.checkpoint)});
  const oracle=Math.max(...values);
  assert.equal(full.result.exhaustiveComplete,true);
  assert.equal(full.result.comparison.candidateDps,oracle);
  assert.equal(full.result.validCombinations,27);
  const loss=result=>100*(oracle-result.comparison.candidateDps)/oracle;
  return {spec:spec.slug,errors:combined?.errors,old:loss(old.result),oldDual:loss(oldDual.result),dual:loss(dual.result),weighted:loss(quick.result),batch:loss(batch.result),full:loss(full.result),seconds,plain:data.empty[0]};
}

test("weighted seed resumes to the exact nonlinear winner, even with misleading weights",async()=>{
  const data={axes:["strength",...axes],probes:[0,1000,[850,1150,850,1150,700,1300,850,1150,850,1150]],
    choices:Array.from({length:6},(_,i)=>[i+1,0,0,0,0]),empty:[0],full:[0,1000,Array.from({length:26},(_,i)=>i===12?1800:1010+i)]};
  const result=await verify(themes.find(t=>t.specId===72),data);
  assert.ok(result.weighted>0);
  assert.equal(result.old,0);
  assert.equal(result.dual,0);
});

if(process.env.GILDRA_WEIGHT_REPORTS) test("replay every native Retail DPS profile",async()=>{
  const rows=[];
  for(const spec of themes){
    const data=JSON.parse(readFileSync(process.env.GILDRA_WEIGHT_REPORTS+"/"+spec.slug+".json","utf8"));
    assert.equal(data.slug,spec.slug);
    rows.push(await verify(spec,data));
  }
  for(const row of rows) assert(row.batch<=1, row.spec+" exceeded one percent after a batch");
  console.log(JSON.stringify(rows));
});

test("four distinct warmup sets survive a yield and keep the joint alternative",async()=>{
  const spec=themes.find(t=>t.specId===72);
  const slopes=Object.fromEntries(["strength",...axes].map(key=>[key,[1,1]]));
  const {options,weightContext,auctionWeightsV1}=fixture(spec,"strength",slopes,
    [[0,80,0,0,0],[0,0,70,0,0],[0,0,0,30,0],[0,0,0,70,0],[20,0,0,0,0],[10,0,0,0,0]]);
  const feet=structuredClone(options[4]);
  Object.assign(feet,{id:"7",auctionId:7});
  Object.assign(feet.candidate,{itemId:1007,slotType:"FEET",inventoryType:8});
  feet.candidate.variants[0].resolution.stats.stragiint=90;
  options.push(feet);
  weightContext.equipped.set("FEET",weightContext.equipped.get("WAIST"));
  auctionWeightsV1.pairResiduals=Object.fromEntries(pairIndices.map(([, ,key])=>[key,key==="haste_rating+mastery_rating"?150:0]));
  const calls=[];
  const input={options,weightContext,baseline:{...measurement(1000),auctionWeightsV1},searchId:"four",loadout:[],
    selectedSlots:[...slots,"FEET"],specId:72,budgetCopper:400,objective:"dps",signal:new AbortController().signal,
    market:{sourceUpdatedAt:new Date().toISOString()},simulate:async items=>{
      const key=items.map(o=>o.id).sort().join("");
      calls.push(key);
      return measurement(key==="2457"?1500:1010);
    }};
  const first=await assembleAuctionGear({...input,maxNewSimulations:1});
  assert.ok(first.checkpoint.seedSelections.length>=4);
  const full=await assembleAuctionGear({...input,maxNewSimulations:64,checkpoint:structuredClone(first.checkpoint)});
  assert.ok(calls.slice(0,4).includes("2457"));
  assert.equal(full.result.comparison.candidateDps,1500);
  assert.equal(full.result.exhaustiveComplete,true);
  assert.equal(full.result.validCombinations,54);
});

if(process.env.GILDRA_AOE_REPORTS) test("paired ratings on five targets with the separate 32-iteration control",()=>{
  const rows=themes.map(spec=>{
    const data=JSON.parse(readFileSync(process.env.GILDRA_AOE_REPORTS+"/"+spec.slug+".aoe.json","utf8"));
    assert.equal(data.slug,spec.slug);
    const [,base,scores]=data.probes;
    const slopes=Object.fromEntries(data.axes.map((key,i)=>[key,[(base-scores[i*2])/150,(scores[i*2+1]-base)/150]]));
    return {spec:spec.slug,errors:verifyPairs(spec,data,slopes).errors};
  });
  for(const row of rows) assert(row.batch<=1, row.spec+" exceeded one percent after a batch");
  console.log(JSON.stringify(rows));
});

test("quick warmup checks a cheaper subset when a marginal fourth purchase hurts the set",async()=>{
  const spec=themes.find(t=>t.specId===72);
  const slopes=Object.fromEntries(["strength",...axes].map(key=>[key,[1,1]]));
  const {options,weightContext,auctionWeightsV1}=fixture(spec,"strength",slopes,
    [[80,0,0,0,0],[60,0,0,0,0],[100,0,0,0,0],[70,0,0,0,0],[50,0,0,0,0],[40,0,0,0,0]]);
  const feet=structuredClone(options[0]);
  Object.assign(feet,{id:"7",auctionId:7,costCopper:300});
  Object.assign(feet.candidate,{itemId:1007,slotType:"FEET",inventoryType:8});
  options.push(feet);
  weightContext.equipped.set("FEET",weightContext.equipped.get("WAIST"));
  auctionWeightsV1.pairResiduals=Object.fromEntries(pairIndices.map(([, ,key])=>[key,0]));
  const input={options,weightContext,baseline:{...measurement(1000),auctionWeightsV1},searchId:"subset",loadout:[],
    selectedSlots:[...slots,"FEET"],specId:72,budgetCopper:600,objective:"dps",signal:new AbortController().signal,
    market:{sourceUpdatedAt:new Date().toISOString()},simulate:async items=>{
      const key=items.map(o=>o.id).sort().join("");
      return measurement(key==="135"?1300:key==="1357"?1250:1010);
    }};
  const quick=await assembleAuctionGear({...input,maxNewSimulations:2});
  assert.equal(quick.result.comparison.candidateDps,1300);
  assert.equal(quick.result.spentCopper,300);
  const full=await assembleAuctionGear({...input,maxNewSimulations:64,checkpoint:structuredClone(quick.checkpoint)});
  assert.equal(full.result.exhaustiveComplete,true);
  assert.equal(full.result.validCombinations,54);
  assert.equal(full.result.comparison.candidateDps,1300);
});

test("rating changes net against purchased socketed gear before the haste/mastery interaction", () => {
  const slopes = Object.fromEntries(["strength",...axes].map(key=>[key,[3,1]]));
  const {options,weightContext,auctionWeightsV1} = fixture({slug:"fury-warrior"}, "strength", slopes, [[0,0,-10,0,0]]);
  auctionWeightsV1.pairResiduals = Object.fromEntries(axes.flatMap((a,i)=>axes.slice(i+1).map(b=>[a+"+"+b,225])));
  const estimate = auctionWeightEstimator({...measurement(1000),auctionWeightsV1},weightContext);
  options[0].candidate.variants[0].resolution.enhancements.socketCount=1;
  assert.equal(estimate(options),undefined);
  assert.equal(estimate.withRatings(options,[0,10,0,0]),1000);
  assert.equal(estimate.withRatings(options,[0,20,10,0]),1035);
  assert.equal(estimate.withRatings(options,[0,0,10,0]),980);
  assert.equal(estimate.withRatings(options,[0,NaN,10,0]),undefined);
});

test("direct component hints use the pinned scaling cap and separate gem and enchant IDs", () => {
  assert.deepEqual(directRatingHint("gem", 192935), [0, 2, 0, 5]);
  assert.deepEqual(directRatingHint("gem", 240861), [0, 11, 0, 4]);
  assert.deepEqual(directRatingHint("enchant", 8020), [0, 22, 0, 0]);
  assert.equal(directRatingHint("gem", 8020), undefined);
  assert.equal(directRatingHint("enchant", 0), undefined);
});

test("level 90 Fury uses measured DBC knees without the unstable pair correction",()=>{
  const slopes={strength:[1,1],crit_rating:[1,1],haste_rating:[1,.9],mastery_rating:[1,1],versatility_rating:[1,1]};
  const rows=[[0,75,-75,0,0],[0,0,300,0,0],[0,75,75,0,0]];
  const spec=themes.find(s=>s.slug==="fury-warrior");
  const {options,weightContext,auctionWeightsV1}=fixture(spec,"strength",slopes,rows);
  const pairResiduals=Object.fromEntries(axes.flatMap((a,i)=>axes.slice(i+1).map(b=>[a+"+"+b,i===0&&b==="haste_rating"?20:0])));
  Object.assign(auctionWeightsV1,{pairResiduals,ratingOrigin90V1:[1000,1320,1000,1000]});
  const wire={...measurement(1000),dpsMean:1000,auctionWeightsV1};
  const estimator=(w=wire)=>auctionWeightEstimator(nativeGearSimulationMeasurement(w),weightContext);
  const score=estimator();
  // Verify the alternate signed estimator independently from rollout policy.
  const signed=score.model.slice();
  signed[18]=20;
  assert.equal(gearNumbers(14,score.encode([options[0]]),signed,1)[0],995);
  [1000,1270,1142.5].forEach((want,i)=>assert.ok(Math.abs(score(options[i])-want)<1e-9));
  assert.equal(score.withRatings([options[0]],[0,75,0,0]),1075);
  assert.equal(score.withRatings([options[1]],[0,21,0,0]),undefined);
  const crossing=estimator({...wire,auctionWeightsV1:{...auctionWeightsV1,ratingOrigin90V1:[1000,1250,1000,1000]}});
  assert.ok(Math.abs(crossing(options[1])-(1000+135*277/142))<1e-9);
  for(const origin of [undefined,[],[1,2,-1,4],[1,2,3,NaN],[1,2,3,"4"]]){
    const legacy=estimator({...wire,auctionWeightsV1:{...auctionWeightsV1,ratingOrigin90V1:origin}});
    assert.deepEqual(options.map(legacy),[1000,1135,1152.5]);
  }
  assert.equal(estimator({...wire,engine:"SimulationCraft different"}).model.length,24);
});

test("level 90 Fire and Shadow retain signed pair corrections only on verified snapshots",()=>{
  for (const slug of ["fire-mage","shadow-priest","outlaw-rogue"]) {
    const spec=themes.find(s=>s.slug===slug);
    const primary=slug==="outlaw-rogue"?"agility":"intellect";
    const slopes=Object.fromEntries([primary,...axes].map(key=>[key,[1,1]]));
    const {options,weightContext,auctionWeightsV1}=fixture(spec,primary,slopes,[[0,75,-75,0,0]]);
    auctionWeightsV1.pairResiduals=Object.fromEntries(pairIndices.map(([, ,key])=>[key,20]));
    auctionWeightsV1.ratingOrigin90V1=[1000,1000,1000,1000];
    const wire={...measurement(1000),dpsMean:1000,auctionWeightsV1};
    const estimate=auctionWeightEstimator(nativeGearSimulationMeasurement(wire),weightContext);
    assert.ok(Math.abs(estimate(options)-(slug==="outlaw-rogue"?1000:995))<1e-9);
  }
});
