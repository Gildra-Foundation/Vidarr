import {normalizeFarmSettings} from "../lib/wow/gearFarm/settings.ts";
import assert from "node:assert/strict";
import {parseAuctionClientFormIntent} from "../lib/wow/auctionGearClient.ts";
import {auctionGearEncounterMatches,parseAuctionGearEncounter} from "../lib/wow/auctionGearScenarios.ts";
import {auctionGearMechanicalKey} from "../lib/wow/auctionGearMechanicalCache.ts";

const spec="fury-warrior";
const policy={version:1,edition:"retail",spec,mode:"priority",trinkets:true,consumables:false,buffs:["raid"],
  rules:["bloodthirst","raging-blow"].map(ability=>({ability,conditions:[]}))};
const fight={scenario:"aoe",fightLengthSeconds:60,targets:4,combatPolicy:policy};
const intent=parseAuctionClientFormIntent({...fight,characterSlug:"test",locale:"ru",objective:"dps",budgetGold:"5",selectedSlots:["NECK"]});
assert.deepEqual(intent?.combatPolicy,policy);
const key=f=>auctionGearMechanicalKey("character",{spec,...parseAuctionGearEncounter(f)});
// The previous compiler omitted Reckless Abandon replacements. Keep native scores reusable.
assert.notEqual(key(fight),"81aec04c3a1e40e7c99144846742b1c4f150c109a9666f86cc3a7a3509e608f8");
assert.equal(key({...fight,combatPolicy:undefined}),"c93f8d74fa32a58c6b98ca8802ede04656912b53a04bf4f095665637a0085bcf");
const delays=[undefined,50,150,300].map(queueLagMs=>queueLagMs===undefined?fight:
  {...fight,combatPolicy:{...policy,queueLagMs}});
for(const invulnerableSeconds of [3,6,10])delays.push({...fight,combatPolicy:{...policy,invulnerableSeconds}});
assert.equal(new Set(delays.map(key)).size,delays.length);
for(const expected of delays)for(const actual of delays){
  assert.equal(auctionGearEncounterMatches(expected,actual),expected===actual);
}
for(const mutation of [{combatPolicy:undefined},{targets:3},{fightLengthSeconds:59},
    ...[{queueLagMs:50},{queueLagMs:150},{queueLagMs:300},{movementYards:14},{movementYards:28},{movementYards:42},{mode:"set"},{rules:[...policy.rules].reverse()},{trinkets:false},{consumables:true},{buffs:[]},
    {rules:[{ability:"bloodthirst",conditions:[{kind:"rage",op:"lte",value:50}]}]}].map(edit=>({combatPolicy:{...policy,...edit}}))]){
  const other={...fight,...mutation};
  assert.notEqual(key(fight),key(other));
  assert.equal(auctionGearEncounterMatches(intent,other),false);
}
for(const edit of [{edition:"forever"},{spec:"arms-warrior"},{rules:[]},{actions:"execute"}])
  assert.equal(parseAuctionClientFormIntent({...intent,combatPolicy:{...policy,...edit}}),null);

const {retailControls,parseCombatPolicy}=await import("../lib/wow/gear/combatPolicy.ts");
const {abilities,hint}=await import("../components/wow/shared/combat/combatCopy.ts");
const {existsSync}=await import("node:fs");
for(const slug of [spec,...Object.keys(retailControls)]){
  const buttons=abilities("retail",slug);
  const rules=buttons.map(b=>({ability:b.key,conditions:[]}));
  for(const button of buttons){
    assert.ok(button.spell>0 && existsSync("public"+button.icon),button.key);
    for(const ru of [true,false])assert.ok(hint(button.key,ru,slug).length>10);
  }
  const p={...policy,spec:slug,rules};
  assert.deepEqual(parseCombatPolicy(p,"retail"),p);
  for(const invulnerableSeconds of [3,6,10,0,null,"3",9,100]){
    const phase={...p,invulnerableSeconds,queueLagMs:50};
    assert.throws(()=>parseCombatPolicy({...phase,movementYards:14},"retail"));
    if([3,6,10].includes(invulnerableSeconds)&&[spec,"fire-mage"].includes(slug)){
      assert.deepEqual(normalizeFarmSettings({...fight,combatPolicy:phase}).combatPolicy,phase);
      assert.deepEqual(parseAuctionClientFormIntent({...intent,combatPolicy:phase}).combatPolicy,phase);
    }else assert.throws(()=>parseCombatPolicy(phase,"retail"));
  }
  for(const queueLagMs of [50,150,300,0,49,301,null,"50"]){
    const timed={...p,queueLagMs,movementYards:14};
    if([50,150,300].includes(queueLagMs)&&[spec,"fire-mage"].includes(slug)){
      assert.deepEqual(normalizeFarmSettings({...fight,combatPolicy:timed}).combatPolicy,timed);
      assert.deepEqual(parseAuctionClientFormIntent({...intent,combatPolicy:timed}).combatPolicy,timed);
    }else assert.throws(()=>parseCombatPolicy(timed,"retail"));
  }
  for(const movementYards of [14,28,42,null,0,1,"14",29,999]){
    const moving={...p,movementYards};
    if([14,28,42].includes(movementYards)&&[spec,"fire-mage"].includes(slug)){
      assert.deepEqual(parseCombatPolicy(moving,"retail"),moving);
      assert.deepEqual(normalizeFarmSettings({...fight,combatPolicy:moving}).combatPolicy,moving);
      assert.deepEqual(parseAuctionClientFormIntent({...intent,combatPolicy:moving}).combatPolicy,moving);
    }else assert.throws(()=>parseCombatPolicy(moving,"retail"));
  }
  if(slug!==spec)assert.throws(()=>parseCombatPolicy({...p,rules:policy.rules},"retail"));
}
