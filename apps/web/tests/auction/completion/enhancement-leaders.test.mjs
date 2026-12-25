import test from 'node:test';
import assert from 'node:assert/strict';
import { retainEnhancementLeaders, refreshEnhancementLeaders, refineEnhancementLeaders,
  visibleEnhancementLeaders } from '../../../lib/wow/auctionEnhancementLeaders.ts';
import { compareGearSimulationResults } from '../../../lib/wow/gearSimulation.ts';

const signal = new AbortController().signal;
const context = {market:{id:'market'},profileFingerprint:'profile',character:{region:'eu'},input:{budgetCopper:1000}};
const sim = (dps,iterations=100) => ({engine:'SimulationCraft A',dps,dpsError:1,confidence:95,iterations});
const row = (key,dps,cost,iterations=100) => ({
  optionIds:[], purchases:[], simulation:sim(dps,iterations),
  comparison:compareGearSimulationResults(sim(1000,iterations),sim(dps,iterations)),
  configuration:{key,status:'priced',slots:[],itemsCopper:0,totalCopper:cost,consumables:[{itemId:7,quantity:2}]}
});
const stage = (...recommendations) => ({recommendations,complete:false});
const saved = () => retainEnhancementLeaders(undefined,stage(row('fast',1150,900),row('cheap',1100,20)),context,Date.now()+60000);
const keys = result => result.recommendations.map(r=>r.configuration.key);

test('keeps DPS and value winners across weaker batches without altering certification',()=>{
  const leaders = saved();
  const weak = stage(row('weak',1050,40));
  assert.deepEqual(keys(visibleEnhancementLeaders(weak,leaders,'dps')),['fast','cheap']);
  assert.deepEqual(keys(visibleEnhancementLeaders(weak,leaders,'value')),['cheap','fast']);
  assert.deepEqual(keys(visibleEnhancementLeaders(stage(row('new',1200,800)),leaders,'dps')),['new','cheap']);
  const final = {...weak,complete:true};
  assert.equal(visibleEnhancementLeaders(final,leaders,'dps'),final);
  assert.equal(visibleEnhancementLeaders(weak,{...leaders,validUntil:0},'dps'),weak);
  assert.deepEqual(keys(retainEnhancementLeaders(leaders,stage(row('other',1800,1,750)),context,Date.now()+1000).stage),['fast','cheap']);
});

test('remeasures both winners against one 750-iteration control before comparing',async()=>{
  const values=[1010,1180,1100];
  const leaders=await refineEnhancementLeaders(saved(),{...context,simulate:async(_items,_signal,_changes,mode)=>{
    assert.equal(mode,'finalist');
    return sim(values.shift(),750);
  }},[],signal);
  assert.equal(values.length,0);
  assert.equal(leaders.stage.recommendations[0].comparison.deltaDps,170);
  assert.deepEqual(keys(visibleEnhancementLeaders(stage(row('other-control',1300,1,750)),leaders,'dps')),['fast','cheap']);
  await assert.rejects(refineEnhancementLeaders(saved(),{...context,simulate:async()=>sim(1010)},[],signal),/invalid_simulation_result/);
});

test('rejects sold lots, changed profiles, changed markets, cancellation and repriced equipment',async()=>{
  const leaders=saved();
  for(const changed of [{market:{id:'other'}},{profileFingerprint:'other'}])
    assert.equal(await refreshEnhancementLeaders(leaders,{...context,...changed},[],signal),undefined);
  await assert.rejects(refreshEnhancementLeaders(leaders,context,[],AbortSignal.abort()));
  const option={id:'id',auctionId:3,candidate:{itemId:42,slotType:'HEAD'},variantKey:'v',quantity:1,costCopper:5};
  for(const r of leaders.stage.recommendations){
    r.optionIds=['id']; r.configuration.itemsCopper=5;
    r.purchases=[{...option,...option.candidate,lotCostCopper:5}];
  }
  assert.ok(await refreshEnhancementLeaders(leaders,context,[option],signal));
  for(const changed of [[],[{...option,costCopper:6}],[{...option,auctionId:4}],[{...option,quantity:2}]])
    assert.equal(await refreshEnhancementLeaders(leaders,context,changed,signal),undefined);
});

test('expired prices require enough stock at all levels within the budget',async()=>{
  const leaders={...saved(),validUntil:0};
  const refresh=ladder=>refreshEnhancementLeaders(leaders,context,[],signal,async(region,ids)=>{
    assert.equal(region,'eu'); assert.deepEqual(ids,[7]);
    const now=new Date().toISOString();
    return {sourceUpdatedAt:now,fetchedAt:now,prices:{7:{ladder}}};
  });
  assert.equal(await refresh([[1,1]]),undefined);
  assert.equal(await refresh([[501,2]]),undefined);
  const fresh=await refresh([[1,1],[2,1]]);
  assert.equal(fresh.stage.recommendations[0].configuration.totalCopper,3);
  assert.equal(leaders.stage.recommendations[0].configuration.totalCopper,900);
});

test('renews a receipt before a long assembly step would hide a valid leader',async()=>{
  const leaders={...saved(),validUntil:Date.now()+9000};
  const renewed=await refreshEnhancementLeaders(leaders,context,[],signal,async()=>{
    const now=new Date().toISOString();
    return {fetchedAt:now,sourceUpdatedAt:now,prices:{7:{ladder:[[20,2]]}}};
  });
  assert.ok(renewed.validUntil>leaders.validUntil);
  assert.equal(renewed.stage.recommendations[0].configuration.totalCopper,40);
});

test('precise refinement retains the faster affordable category and refreshes its price',async()=>{
  const leader=row('both',1200,450);
  const gem={itemId:7,quantity:1,kind:'gem',quotedCopper:150};
  const scroll={itemId:8,quantity:1,kind:'enchant',quotedCopper:300};
  const change={itemId:42,slotType:'CHEST',enchantId:900,gems:[{itemId:7,index:0}]};
  const original=leader.configuration;
  const bare={...original,key:'bare',consumables:[],totalCopper:0};
  const gems={...original,key:'gems',consumables:[{...gem,quotedCopper:1}],totalCopper:1,
    ownedChanges:[{...change,enchantId:undefined}]};
  const enchants={...original,key:'enchants',consumables:[scroll],totalCopper:300,
    ownedChanges:[{...change,gems:[]}]};
  Object.assign(original,{consumables:[gem,scroll],ownedChanges:[change],previewAlternatives:[bare,gems,enchants,gems]});
  const leaders=retainEnhancementLeaders(undefined,stage(leader),context,Date.now()+60000);
  let calls=0;
  const result=await refineEnhancementLeaders(leaders,{...context,simulate:async(_items,_signal,changes)=>{
    calls++;
    const edit=changes?.[0];
    return sim(1000+(edit?.gems.length?150:0)-(edit?.enchantId?30:0),750);
  }},[],signal);
  assert.equal(calls,4,'baseline, both, gems, enchants');
  assert.deepEqual(keys(result.stage),['gems']);
  assert.equal(result.stage.recommendations[0].configuration.totalCopper,150);
  assert.equal(result.stage.recommendations[0].configuration.previewAlternatives,undefined);
  assert.equal(gems.totalCopper,1);
});

test('finalist verification respects native capacity and keeps deterministic results',async()=>{
  for(const capacity of [1,2]){
    let active=0,peak=0,count=0;
    const simulate=Object.assign(async(_items,_signal,changes)=>{
      if(!changes)return sim(1000,750);
      const index=count++;
      peak=Math.max(peak,++active);
      if(index===0)await new Promise(resolve=>setImmediate(resolve));
      active--;
      return sim(index===0?1200:1100,750);
    },{concurrency:async()=>capacity});
    const result=await refineEnhancementLeaders(saved(),{...context,simulate},[],signal);
    assert.equal(peak,capacity);
    assert.equal(count,2);
    assert.deepEqual(keys(result.stage),['fast','cheap']);
  }
});

test('a failed finalist cancels and drains its sibling before returning',async()=>{
  let count=0,drained=false;
  const simulate=Object.assign(async(_items,sig,changes)=>{
    if(!changes)return sim(1000,750);
    if(count++===0)throw Error('native_failure');
    await new Promise(resolve=>sig.addEventListener('abort',resolve,{once:true}));
    drained=true;
    sig.throwIfAborted();
  },{concurrency:async()=>2});
  await assert.rejects(refineEnhancementLeaders(saved(),{...context,simulate},[],signal),/native_failure/);
  assert.equal(drained,true);
  assert.equal(signal.aborted,false);
});

function interactive(simulate) {
  return {...context,market:{...context.market,sourceUpdatedAt:new Date().toISOString()},simulate};
}

test("adaptive DPS verifies a close pair with the equipped control and excludes a distant third",async()=>{
  const values=[1000,1100,1102,1010,1005,1090,1120], modes=[];
  const request = saved();
  request.stage.recommendations.push(row("third",1010,5));
  const current = interactive(async(_items,_signal,_changes,mode)=>{
    modes.push(mode);
    return sim(values.shift(),mode==="confirm"?2000:750);
  });
  const result=await refineEnhancementLeaders(request,current,[],signal,true);
  assert.deepEqual(modes,["finalist","finalist","finalist","finalist","confirm","confirm","confirm"]);
  assert.deepEqual(keys(result.stage),["fast"]);
  assert.equal(result.stage.recommendations[0].comparison.baselineDps,1005);
});

test("adaptive confirmation is bounded by five, unresolved and negative results keep equipped gear",async()=>{
  const request=saved();
  for(let i=0;i<8;i++)request.stage.recommendations.push(row("alternative"+i,1050,50));
  let confirmations=0;
  const current=interactive(async(_items,_signal,changes,mode)=>{
    if(mode==="confirm") confirmations++;
    return sim(changes?1100:1000,mode==="confirm"?2000:750);
  });
  const tie=await refineEnhancementLeaders(request,current,[],signal,true);
  assert.deepEqual(tie.stage.reasons,["purchase_unresolved"]);
  assert.deepEqual(tie.stage.recommendations,[]);
  assert.equal(confirmations,6);
  const negative=interactive(async(_items,_signal,changes)=>sim(changes?900:1000,750));
  assert.equal(await refineEnhancementLeaders(saved(),negative,[],signal,true),undefined);
});

test("adaptive confirmation rejects cancellation, expired markets and profile drift",async()=>{
  for(const reason of ["cancel","profile","stale"]){
    const controller=new AbortController();
    const current=interactive(async(_items,_signal,changes,mode)=>{
      if(mode==="confirm"){
        if(reason==="cancel") controller.abort();
        if(reason==="profile") current.profileFingerprint="other";
        if(reason==="stale") current.market.sourceUpdatedAt="2020-01-01T00:00:00Z";
      }
      return sim(changes?1100:1000,mode==="confirm"?2000:750);
    });
    await assert.rejects(refineEnhancementLeaders(saved(),current,[],controller.signal,true),/abort|expired|stale/i);
  }
});

test("equipped gear in the unresolved set has its own reason",async()=>{
  const current=interactive(async(_items,_signal,changes,mode)=>sim(changes?1002:1000,mode==="confirm"?2000:750));
  const result=await refineEnhancementLeaders(saved(),current,[],signal,true);
  assert.deepEqual(result.stage.reasons,["equipped_unresolved"]);
  assert.deepEqual(result.stage.recommendations,[]);
});

test('close improvements stay separate from winners and require every price to survive refresh',async()=>{
  const current=interactive(async(_items,_signal,changes,mode)=>sim(changes?1100:1000,mode==='confirm'?2000:750));
  const request=saved();
  request.stage.recommendations[1].configuration.consumables[0].itemId=8;
  const tie=await refineEnhancementLeaders(request,current,[],signal,true);
  assert.equal(tie.stage.comparablePurchases.length,2);
  assert.equal(tie.validUntil,0);
  const quote=async()=>({prices:{7:{ladder:[[40,2]]},8:{ladder:[[15,2]]}},
    sourceUpdatedAt:new Date().toISOString(),fetchedAt:new Date().toISOString()});
  const refreshed=await refreshEnhancementLeaders(tie,current,[],signal,quote);
  assert.deepEqual(refreshed.stage.recommendations,[]);
  assert.deepEqual(refreshed.stage.comparablePurchases.map(r=>r.configuration.totalCopper),[30,80]);
  const sold=async()=>({...await quote(),prices:{7:{ladder:[[40,2]]}}});
  assert.equal(await refreshEnhancementLeaders(tie,current,[],signal,sold),undefined);
});

test('a runner-up overlapping equipped DPS is not presented as an independent upgrade',async()=>{
  const values=[1000,1007,1004,1000,1007,1004];
  const current=interactive(async(_items,_signal,_changes,mode)=>sim(values.shift(),mode==='confirm'?2000:750));
  const result=await refineEnhancementLeaders(saved(),current,[],signal,true);
  assert.deepEqual(result.stage.recommendations,[]);
  assert.equal(result.stage.comparablePurchases,undefined);
});

test('an unpriceable preview does not suppress a later priced finalist with the same key',async()=>{
  const first=row('first',1100,100), second=row('second',1200,200);
  first.configuration.consumables=[{kind:'gem',itemId:7,quantity:1,quotedCopper:100}];
  second.configuration.consumables=[{kind:'gem',itemId:7,quantity:2,quotedCopper:200}];
  first.configuration.previewAlternatives=[structuredClone(second.configuration)];
  const values=[1000,1100,1200];
  const result=await refineEnhancementLeaders({...saved(),stage:stage(first,second)},
    {...context,simulate:async()=>sim(values.shift(),750)},[],signal);
  assert.equal(values.length,0);
  assert.equal(keys(result.stage)[0],'second');
});
