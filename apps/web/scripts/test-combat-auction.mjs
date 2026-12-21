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
for(const mutation of [{combatPolicy:undefined},{targets:3},{fightLengthSeconds:59},
    ...[{mode:"set"},{rules:[...policy.rules].reverse()},{trinkets:false},{consumables:true},{buffs:[]},
    {rules:[{ability:"bloodthirst",conditions:[{kind:"rage",op:"lte",value:50}]}]}].map(edit=>({combatPolicy:{...policy,...edit}}))]){
  const other={...fight,...mutation};
  assert.notEqual(key(fight),key(other));
  assert.equal(auctionGearEncounterMatches(intent,other),false);
}
for(const edit of [{edition:"forever"},{spec:"arms-warrior"},{rules:[]},{actions:"execute"}])
  assert.equal(parseAuctionClientFormIntent({...intent,combatPolicy:{...policy,...edit}}),null);
