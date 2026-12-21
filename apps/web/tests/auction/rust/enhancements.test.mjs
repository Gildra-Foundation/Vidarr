import { test } from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { optimizeAuctionGearEnhancements } from "../../../lib/wow/auctionGearEnhancementOptimizer.ts";

const score = dps => ({dps,dpsError:0.125,confidence:95,iterations:750,engine:"SimulationCraft fixture"});
const gem = (n,extra={}) => ({key:"g"+n,kind:"gem",consumableItemId:n,simulationId:n,...extra});
const unique = gem(2,{uniqueEquipped:true});
const gems = [gem(1),unique,gem(3,{category:{id:"pair",limit:2}}),gem(4,{category:{id:"pair",limit:1}})];
const enchant = {...gem(5),kind:"enchant",profession:{id:110,rank:5}};

// Reference digest captured before replacing the suffix walk. Each page, including
// proof counters and the two independent winners, must survive serialization.
test("Jewels, professions, progressive stock and exact budget resume at the same digit",async()=>{
  const digest = createHash("sha256");
  let pages=0, calls=0;
  for (const budget of [50,52,54,60,74,100]) for (const skilled of [false,true]) {
    const now = 1765000000000;
    const input={
      now, exhaustive:true,simulationIdentity:"equipment",character:{professions:{110:skilled ? 5 : 4}},
      itemsCopper:50,budgetCopper:budget,baseline:score(1000),objective:skilled?"value":"dps",
      slots:[0,1].map(i=>({slotType:"X"+i,variantKey:"v"+i,metadataKey:"m",owned:!i,allowOwnedChanges:true,
        sockets:[{key:"a"},{key:"b"}],...(!i?{ownedItemId:801,installed:{gems:[unique,null]}}:{})})),
      catalog:{version:"synthetic",complete:true,resolve:s=>({verified:true,enchantApplicable:s.owned,
        enchantChoices:[enchant],gemChoices:{a:gems,b:gems}})},
      prices:{sourceUpdatedAt:new Date(now-1).toISOString(),prices:{
        1:{ladder:[[2,1],[4,2]]},2:{ladder:[[4,2]]},3:{ladder:[[1,2]]},4:{ladder:[[3,3]]},5:{ladder:[[6,2]]}}},
      signal:new AbortController().signal,limits:{configurations:17,simulations:7},
      simulate:async c=>{
        calls++;
        assert.ok(c.totalCopper<=budget);
        const ids=c.slots.flatMap(s=>s.gemIds);
        assert.ok(ids.filter(x=>x===2).length<=1);
        assert.ok(ids.filter(x=>x>=3).length<=(ids.includes(4)?1:2));
        const count=ids.filter(x=>x===1).length;
        assert.ok(count<=3);
        if(count) assert.equal(c.consumables.find(x=>x.itemId===1).quotedCopper,2+4*(count-1));
        assert.equal(c.totalCopper,50+c.consumables.reduce((v,r)=>v+r.quotedCopper,0));
        return score(1000+ids.reduce((v,x)=>v+x,0)+c.slots[0].enchantId);
      }
    };
    let page;
    do {
      page=await optimizeAuctionGearEnhancements({...input,checkpoint:page&&structuredClone(page.checkpoint)});
      assert.ok(++pages<5000);
      digest.update(JSON.stringify(page));
    }while(!page.complete);
  }
  assert.deepEqual([pages,calls,digest.digest("hex")],[241,1527,"6f20752d29d4c4d7d32659ceb74fc1885047867a8941a3ef3a6bf61af684a52f"]);
});

test("Confirmed improvement per gold keeps both confidence endpoints and exact tie rules",async()=>{
  const {compareAuctionEnhancementValue,trackValuePrecision}=await import("../../../lib/wow/auctionGearEnhancementOptimizer.ts");
  const baseline=score(1079.625);
  const rows=Array.from({length:48},(_,i)=>({configuration:{key:String(99-i),totalCopper:[0,1,3,7,9,10,1e9][i%7]},simulation:score(1080+(i%6)/64)}));
  const order=ref=>(a,b)=>{
    const x=a.configuration.totalCopper,y=b.configuration.totalCopper;
    return x/(a.simulation.dps-ref)-y/(b.simulation.dps-ref) || b.simulation.dps-a.simulation.dps ||
      x-y || a.configuration.key.localeCompare(b.configuration.key);
  };
  const endpoints={};
  for (const a of rows) {
    for(const b of rows) assert.equal(compareAuctionEnhancementValue(a,b,baseline.dps),order(baseline.dps)(a,b));
    trackValuePrecision(endpoints,a,row=>row,baseline);
    const prefix=rows.slice(0,rows.indexOf(a)+1);
    for(const [side,factor] of [["lower",-1.96],["upper",1.96]]){
      const reference=baseline.dps+factor*baseline.dpsError;
      assert.equal(endpoints[side],prefix.filter(x=>x.simulation.dps>reference).sort(order(reference))[0]);
    }
  }
});

test("Only pinned catalog choices reuse canonical objects, including every nested field",async()=>{
  const {auctionEnhancementRecords,normalizedEnhancement,isCatalogChoice}=await import("../../../lib/wow/auctionEnhancementCatalog.ts");
  const canonical=x=>Array.isArray(x)?x.map(canonical):x && typeof x==="object"?
    Object.fromEntries(Object.entries(x).sort(([a],[b])=>a.localeCompare(b)).map(([k,v])=>[k,canonical(v)])):x;
  for (const row of auctionEnhancementRecords) {
    const current=normalizedEnhancement(row);
    assert.equal(isCatalogChoice(current),true);
    assert.equal(current,normalizedEnhancement(row));
    assert.equal(JSON.stringify(current),JSON.stringify(canonical({...row,category:row.category && {...row.category,id:String(row.category.id)}})));
    for(const object of [row,current,current.sourceRowIds,current.category,current.profession].filter(Boolean))
      assert.ok(Object.isFrozen(object));
  }
  const mutable=structuredClone(auctionEnhancementRecords[0]);
  assert.equal(isCatalogChoice(normalizedEnhancement(mutable)),false);
  mutable.key="new";
  assert.equal(normalizedEnhancement(mutable).key,"new");
});

test("Fast enhancement seeds preserve standalone cheap choices and cover late slots",async()=>{
  const now=1765000000000;
  const digest=createHash("sha256");
  for (const width of [1,2,5,11,12,16,20]) for (const preview of [true,false]){
    const choices=Array.from({length:6},(_,i)=>gem(101+i));
    const input={now,preview,exhaustive:false,simulationIdentity:"equipment",character:{},
      itemsCopper:0,budgetCopper:500,baseline:score(1000),objective:"value",
      slots:Array.from({length:width},(_,i)=>({slotType:"X"+i,variantKey:"v"+i,metadataKey:"m",owned:false,
        sockets:[{key:"a"}]})),
      catalog:{version:"synthetic",complete:true,resolve:()=>({verified:true,enchantApplicable:false,
        enchantChoices:[],gemChoices:{a:choices}})},
      prices:{sourceUpdatedAt:new Date(now-1).toISOString(),prices:Object.fromEntries(choices.map((e,i)=>
        [e.consumableItemId,{ladder:[[2+i,20]]}]))},signal:new AbortController().signal,
      limits:{configurations:17,simulations:1},simulate:async()=>score(1100)};
    const page=await optimizeAuctionGearEnhancements(input);
    assert.ok(page.checkpoint.seedSelections.length>0);
    digest.update(JSON.stringify(page.checkpoint.seedSelections));
  }
  assert.equal(digest.digest("hex"),"2a8bd4c1a15c7310e5f31dd7e1f16308b60a5daeaaa27e8d5e8ae70941f43a66");
});
