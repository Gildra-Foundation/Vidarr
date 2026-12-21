import {chromium} from "playwright";
import {randomBytes} from "node:crypto";
import {mkdirSync,writeFileSync} from "node:fs";
import assert from "node:assert/strict";
// Isolated queue only. This test fills the queue and must never target a shared server.
const host="http://127.0.0.1:51965",api=host+"/api/wow/forever/auction";
const revision=process.argv[2],d=process.argv[3],newUI=!process.argv.includes("--before");
assert.match(revision,/^[0-9a-f]{9,40}$/);
mkdirSync(d,{recursive:true});
const browser=await chromium.launch();
const rows=[];
const input={demo:"mage-fire",slots:[1],source:"loot",mode:"full",locations:["scholomance"]};
async function fill(){
  const headers={"X-Search-Owner":randomBytes(32).toString("hex"),"Content-Type":"application/json"};
  const url="http://127.0.0.1:51964/jobs";
  const res=await fetch(url,{headers,method:"POST",body:JSON.stringify(input)});
  assert.equal(res.status,202);
  const {id}=await res.json();
  return async()=>assert.equal((await fetch(url+"/"+id,{method:"DELETE",headers})).status,200);
}
try {
for(const lang of ["ru","en"])for(const width of [390,1440]){
 const ru=lang==="ru";
 const c=await browser.newContext({locale:lang,viewport:{width,height:width===390?844:960},reducedMotion:"reduce"});
 const page=await c.newPage(),errors=[];
 page.on("pageerror",e=>errors.push(e.name));
 page.setDefaultTimeout(16000);
 await page.goto(host+(ru?"/ru":"")+"/wow/forever/auction",{waitUntil:"domcontentloaded"});
 await page.locator('#fa-profile option[value="mage-fire"]').waitFor({state:"attached"});
 const decline=page.getByRole("button",{name:ru?"Отклонить":"Decline"});
 if(await decline.count())await decline.click();
 await page.locator("#fa-profile").selectOption("mage-fire");
 await page.locator("#fa-source").selectOption("loot");
 await page.locator("#fa-slot-1").click();
 await page.locator("#fa-location-scholomance").click();
 const submit=page.locator('#auction-search button[type=submit]');
 const alert=page.locator('#auction-search [role=alert]');
 const post=async()=>{
  const wait=page.waitForResponse(r=>r.url()===api&&r.request().method()==="POST");
  await submit.click();return await wait;
 };
 const release=[];
 for(let i=0;i<12;i++)release.push(await fill());
 const full=await post();
 assert.equal(full.status(),429);
 assert.equal((await full.json()).error,"Search queue is full");
 const notice=newUI?page.locator('[data-admission] [role=status]'):alert;
 await notice.waitFor();
 const fullText=(await notice.innerText()).trim();
 assert.equal(fullText,newUI?(ru?"Очередь заполнена. Повторим автоматически…":"Queue full. Retrying automatically…"):"Search queue is full");
 assert.equal(await submit.isEnabled(),!newUI);
 await notice.scrollIntoViewIfNeeded();
 await page.screenshot({path:d+"/capacity-"+revision+"-"+lang+"-"+width+".png"});
 const overflow=await page.evaluate(()=>document.documentElement.scrollWidth-window.innerWidth);
 assert(overflow<=0);
 if(newUI) {
   await page.locator("[data-admission] button").click();
   await notice.waitFor({state:"detached"});
 }
 for(const fn of release)await fn();
 const started=await page.evaluate(async({api,input})=>{
  const r=await fetch(api,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(input)});
  return {status:r.status,id:(await r.json()).id};
 },{api,input});
 assert.equal(started.status,202);
 const active=await post();
 assert.equal(active.status(),429);
 assert.equal((await active.json()).error,"You already have an active search");
 const activeText=newUI?(ru?"У вас уже идёт подбор.":"You already have a search in progress."):"You already have an active search";
 await alert.filter({hasText:activeText}).waitFor();
 const action=ru?"Открыть текущий подбор":"Open current search";
 const text=(await alert.innerText()).trim();
 await alert.scrollIntoViewIfNeeded();
 await page.screenshot({path:d+"/active-"+revision+"-"+lang+"-"+width+".png"});
 if(newUI){
  const read=page.waitForResponse(r=>r.url()===api+"?id="+started.id&&r.request().method()==="GET");
  await alert.getByRole("button",{name:action}).click();
  assert.equal((await read).status(),200);
  const stop=page.getByRole("button",{name:ru?"Остановить":"Stop search",exact:true});
  await stop.waitFor();
  const cancel=page.waitForResponse(r=>r.request().method()==="DELETE"&&r.url()===api+"?id="+started.id);
  await stop.click();
  assert.equal((await (await cancel).json()).state,"cancelled");
  await page.waitForFunction(()=>!document.querySelector("#auction-search button[type=submit]").disabled);
  const retry=await post();
  assert.equal(retry.status(),202);
  const next=await retry.json();
  assert.notEqual(next.id,started.id);
  assert.equal(next.state,"queued");
  // The pending job response intentionally omits the private request.
  const sent=retry.request().postDataJSON();
  assert.deepEqual(sent, full.request().postDataJSON());
  assert.deepEqual(sent.slots,[1]);
  assert.deepEqual(sent.locations,["scholomance"]);
  const again=page.waitForResponse(r=>r.request().method()==="DELETE"&&r.url()===api+"?id="+next.id);
  await stop.click();
  assert.equal((await (await again).json()).state,"cancelled");
 }else{
  assert.equal(await page.evaluate(async url=>(await fetch(url,{method:"DELETE"})).status,api+"?id="+started.id),200);
 }
 assert.deepEqual(errors,[]);
 rows.push({lang,width,fullText,activeText:text,fullStatus:429,duplicateStatus:429,overflow,errors,reopenedAndRetried:newUI});
 console.log("PASS",lang,width,newUI);
 await c.close();
}
writeFileSync(d+"/queue-"+revision+".json",JSON.stringify({revision,rows},null,2)+"\n");
}finally{await browser.close();}
