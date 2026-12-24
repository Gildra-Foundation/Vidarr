import test from 'node:test';
import assert from 'node:assert/strict';
import {marketSeeds,newMarketCursor} from '../../../lib/wow/auctionGearMarketSeeds.ts';

function market(count=50,budgetCopper=60000) {
  const selectedSlots=['FINGER_1','FINGER_2'];
  const context={input:{selectedSlots,budgetCopper},specId:72,loadout:[]};
  const options=[];
  for(let i=1;i<=count;i++) for(const slotType of selectedSlots){
    const variantKey='ring-'+i;
    const candidate={slotType,itemId:900000+i,name:variantKey,itemClassId:4,itemSubclassId:0,inventoryType:11,
      constraints:{requiredLevel:90,uniqueEquipped:true},compatibility:{specId:72},eligible:true,
      variants:[{key:variantKey,itemLevel:300+i,bonusIds:[],modifiers:[],contextId:0}]};
    options.push({candidate,variantKey,id:slotType+'-'+i,auctionId:i,costCopper:i*1000,quantity:1});
  }
  return {context,options};
}

const signal=new AbortController().signal;
const key=options=>options.map(o=>o.id).sort().join(',');

test('interrupted 2601-position market matches direct enumeration, including one unfinished lane',async()=>{
  const {context,options}=market();
  const expected=new Set();
  for(let a=0;a<=50;a++) for(let b=0;b<=50;b++){
    if(a===b||a+b>60) continue;
    expected.add([a&&'FINGER_1-'+a,b&&'FINGER_2-'+b].filter(Boolean).join(','));
  }
  const cursor=newMarketCursor();
  const first=marketSeeds(context,options,signal,()=>false,cursor);
  const a=(await first.next()).value,b=(await first.next()).value;
  b.commit();
  const received=new Set([key(b.options)]);
  assert.deepEqual(cursor.pending,[a.position]);
  let checkpoint=JSON.parse(JSON.stringify(cursor)),pages=0;
  while(checkpoint.pending.length||checkpoint.next!==checkpoint.count){
    const start=received.size;
    for await(const row of marketSeeds(context,options,signal,()=>received.size-start>=73,checkpoint)){
      if(received.size===1) assert.equal(row.position,a.position);
      const id=key(row.options);
      assert.ok(!received.has(id),id);
      received.add(id);
      row.commit();
    }
    checkpoint=JSON.parse(JSON.stringify(checkpoint));
    assert.ok(++pages<50);
  }
  assert.equal(checkpoint.count,'2601');
  assert.ok(pages>10);
  assert.deepEqual(received,expected);
});

test('reject impossible cursor positions and duplicate lane claims',async()=>{
  const {context,options}=market(10);
  for(const cursor of [{next:'0',pending:[]},{next:'122',pending:[]},{next:'2',pending:['2']},
    {next:'2',pending:['1','1']},{next:'1',count:'11',pending:[]}]){
    await assert.rejects(marketSeeds(context,options,signal,()=>false,cursor).next(),/invalid_search_checkpoint/);
  }
});
