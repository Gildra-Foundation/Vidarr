import {execFile} from "node:child_process";
import {promisify} from "node:util";
import {mkdtemp, readFile, rm, writeFile} from "node:fs/promises";
import {tmpdir} from "node:os";
import {resolve} from "node:path";
import {fileURLToPath} from "node:url";
import {assembleAuctionGear} from "../apps/web/lib/wow/auctionGearPlanner.ts";
import {nativeGearSimulationMeasurement} from "../apps/web/lib/wow/gearSimulation.ts";

const execute = promisify(execFile);
const local = name => fileURLToPath(new URL(name, import.meta.url));
process.env.GILDRA_GEAR_WASM ||= local("gear.wasm");

export const presets = {
  retail: [[240918,240892],[240914,240906]].map((gems,i) =>
    ({slot:"NECK",item:268265,bonus:[13335,13848,13987],gems,price:i ? 3 : 1})),
  forever: [{item:12103,price:1},{item:22403,price:3}],
};
export const available = {
  retail: Boolean(process.env.SIMC),
  forever: Boolean(process.env.FOREVER_DB && process.env.FOREVER_SCORE),
};
const slots = {NECK:["neck",2],HEAD:["head",1],SHOULDER:["shoulders",3],BACK:["back",16],
  CHEST:["chest",5],WRIST:["wrists",9],HANDS:["hands",10],WAIST:["waist",6],LEGS:["legs",7],FEET:["feet",8]};
const positive = n => Number.isSafeInteger(n) && n > 0 && n <= 1000000000;
const ids = a => Array.isArray(a) && a.length <= 20 && a.every(positive);

export async function pick({edition,objective,budget,offers,live=false}) {
  if (!Object.hasOwn(presets,edition) || !["dps","value"].includes(objective) ||
      !Number.isInteger(budget) || budget<0 || budget>10000000 ||
      typeof live!=="boolean" || (live && !available[edition]) ||
      !Array.isArray(offers) || !offers.length || offers.length>8 ||
      !offers.every(o=>o && positive(o.price) && positive(o.item)))
    throw Error("Проверьте параметры подбора и цены.");
  if (!live) {
    if (offers.length!==2) throw Error("Для повтора нужны два лота.");
    offers = presets[edition].map((row,i)=>({...row,price:offers[i].price}));
  }
  if (edition==="forever") {
    const child = execute(process.env.PYTHON || "python3",["-B",local("forever.py")],{timeout:120000});
    child.child.stdin.end(JSON.stringify({budget,offers,live}));
    const {stdout} = await child;
    const r = JSON.parse(stdout);
    const best = objective==="dps" ? r.bestDps : r.bestValue;
    return {winner:best?.purchases[0]?.name,price:(best?.copper||0)/10000,
      baseline:r.baselineDps,dps:best?.dps??r.baselineDps,checked:r.scored,details:r};
  }
  if (!offers.every(o=>Object.hasOwn(slots,o.slot) && ids(o.gems??[]) && ids(o.bonus??[]) &&
      (o.enchant===undefined || positive(o.enchant)))) throw Error("Проверьте слоты и ID предметов.");
  return retail(offers,budget,objective,live);
}

// Recorded GE03.34 candidate and finalist measurements from test-combat-selection.
const replay = {
  100:[[34131.266469,336.938037],[34663.174754,320.684305],[34601.779860,300.661737]],
  750:[[33893.379077,114.337400],[34906.687750,125.328941],[35114.343027,122.049342]],
};

async function simulate(rows,iterations) {
  const dir = await mkdtemp(resolve(tmpdir(),"vidarr-"));
  try {
    let profile = await readFile(process.env.SIMC_PROFILE || local("../apps/web/tests/auction/item-effects/fury.simc"),"utf8");
    for (const row of rows) {
      const key = slots[row.slot][0];
      const line = new RegExp("^"+key+"=.*$","m");
      if (!line.test(profile)) throw Error("Нет слота "+key);
      const fields = [key+"=,id="+row.item];
      if (row.bonus?.length) fields.push("bonus_id="+row.bonus.join("/"));
      if (row.gems?.length) fields.push("gem_id="+row.gems.join("/"));
      if (row.enchant) fields.push("enchant_id="+row.enchant);
      profile = profile.replace(line,fields.join(","));
    }
    await writeFile(resolve(dir,"actor.simc"),profile);
    await execute(resolve(process.env.SIMC),["actor.simc","iterations="+iterations,"threads=1",
      "seed=3241701","target_error=0","confidence=0.95","json2=result.json"],{cwd:dir,timeout:60000});
    const {sim} = JSON.parse(await readFile(resolve(dir,"result.json"),"utf8"));
    const dps = sim.players[0].collected_data.dps;
    if (sim.players.length!==1 || sim.options.iterations!==iterations || ![iterations-1,iterations].includes(dps.count)) throw Error("Неполный замер SimulationCraft");
    return [dps.mean,dps.mean_std_dev];
  } finally {
    await rm(dir,{recursive:true,force:true});
  }
}

async function retail(offers,budget,objective,live) {
  const options = offers.map(({slot,item,bonus=[],gems=[],enchant,price},i)=>({
    id:(i+1)+":"+slot,auctionId:i+1,quantity:1,costCopper:price*10000,
    customization:{gemIds:gems,enchantId:enchant},variantKey:"base",
    candidate:{entityId:"item-"+item,itemId:item,slotType:slot,name:slot+" #"+item+" · "+(i+1),
      itemClassId:4,itemSubclassId:slot==="NECK"?0:slot==="BACK"?1:4,inventoryType:slots[slot][1],
      itemLevel:344,constraints:{requiredLevel:1,uniqueEquipped:false},eligible:true,rejectionReasons:[],
      variants:[{key:"base",itemLevel:344,contextId:0,bonusIds:bonus}]},
  }));
  const measurements=[];
  const measure = iterations => async selected => {
    const ids = selected.map(o=>o.auctionId);
    const [dpsMean,dpsError] = live ? await simulate(ids.map(id=>offers[id-1]),iterations) :
      replay[iterations][ids[0]??0];
    measurements.push({ids,iterations,dpsMean,dpsError});
    return nativeGearSimulationMeasurement({dps:Math.round(dpsMean),dpsMean,dpsError,confidence:95,
      iterations,engine:live?"SimulationCraft local":"SimulationCraft GE03.34"});
  };
  const input = {searchId:"local",objective,budgetCopper:budget*10000,options,
    selectedSlots:[...new Set(offers.map(o=>o.slot))],preciseSingleCards:true,loadout:[],specId:72,
    market:{sourceUpdatedAt:new Date().toISOString()},signal:AbortSignal.timeout(300000),
    simulate:measure(100),recheckEquipment:measure(750),simulationConcurrency:1,maxNewSimulations:32};
  let checkpoint;
  for(let turn=0;turn<16;turn++){
    const step = await assembleAuctionGear({...input,checkpoint});
    const r=step.result;
    if(r.exhaustiveComplete){
      const best=r.bestConfirmed;
      const baseline=best?.comparison.baselineDps??r.comparison.baselineDps;
      return {winner:best?.purchases.map(p=>p.name).join(" + "),price:(best?.spentCopper||0)/10000,
        baseline,dps:best?.comparison.candidateDps??baseline,checked:r.combinationsChecked,
        details:{measurements,bestDps:r.bestDpsConfirmed,bestValue:r.bestValueConfirmed}};
    }
    checkpoint=step.checkpoint;
  }
  throw Error("Сократите список лотов.");
}
