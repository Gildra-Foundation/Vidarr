/** Run with Node --experimental-transform-types and a local web release or DEV.
 * Anonymous browser. All account, profile, workspace and job traffic is synthetic. */
import assert from "node:assert/strict";
import {join} from "node:path";
import { readFileSync } from "node:fs";
import { gunzipSync } from "node:zlib";
import { chromium, expect } from "playwright/test";
import { furybarFixture } from "../../../lib/wow/characterAudit.ts";

const base = new URL(process.argv[2]);
assert.ok(base.origin==="https://dev.wowarcana.com" || base.hostname==="127.0.0.1");
const controls=JSON.parse(gunzipSync(readFileSync(new URL("../../../../../scripts/forever-auction/reference/controls.json.gz",import.meta.url))));
const profiles = [controls["warrior-fury"],controls["hunter-marksmanship"]];
const imports = profiles.map((profile,i)=>({id:"forever-fixture"+i,name:"Fixture"+i,realm:"EU",className:i?"hunter":"warrior",level:60,profile}));
const retail = {id:furybarFixture.slug,name:"Fixture Retail",realm:"EU",className:"warrior",classId:1,level:90};
const account = {edition:"retail",retail,forever:{id:imports[0].id},imports,favorites:[],builds:[]};
const endpoint="/api/wow/forever/auction";
const plans="/api/wow/auction-gear-plans";
const browser=await chromium.launch();
async function exercise(path,run,{mobile=false,signedIn=true}={}) {
  const page=await browser.newPage({baseURL:base.origin,serviceWorkers:"block",reducedMotion:"reduce",
    viewport:mobile?{width:390,height:844}:{width:1400,height:910},isMobile:mobile,hasTouch:mobile});
  const requests=[],errors=[];
  const gate=Promise.withResolvers();
  let directoryReads=0;
  page.on("pageerror",e=>errors.push(e.message));
  await page.route("**/*",async route=>{
    const r=route.request(), url=new URL(r.url()), p=url.pathname;
    if(url.origin!==base.origin) return route.abort();
    if(!p.startsWith("/api/")) return route.continue();
    const send=json=>route.fulfill({json});
    if(p==="/api/auth/status")return send({connected:true,owner:"fake-session",accountName:"QA"});
    if(p.startsWith("/api/wow/workspace"))return send({revision:2,documents:url.searchParams.get("character")==="arcana--account--settings"
      ? [{kind:"character-settings",revision:1,payload:account}]:[]});
    if(p===endpoint || p===plans) {
      if(r.method()==="POST"){
        const body=r.postDataJSON();
        requests.push({p,body});
        if(path==="/" && body.precalibrate) await gate.promise;
        return send(p===plans?{ready:true}:{preparing:!!body.precalibrate});
      }
      if(p===plans) return send({activeJob:null,job:null});
      directoryReads++;
      return send({houses:[{id:111,faction:1,name:"Alliance"},{id:113,faction:2,name:"Horde"}],profiles:[],locations:[],signedIn});
    }
    if(p==="/api/wow/characters/"+retail.id)
      return send({snapshot:{...furybarFixture,activeTalentLoadout:"never forward this value"}});
    return send({});
  });
  const preparations=()=>requests.filter(x=>x.body.precalibrate);
  try {
    await page.clock.install();
    await page.goto(path,{waitUntil:"domcontentloaded",timeout:60000});
    await run(page,preparations,requests);
    if (!signedIn) assert.equal(directoryReads,1,"Check the session before sending the saved profile");
    if (process.env.CALIBRATION_SHOTS) {
      await page.evaluate(async()=>{await document.fonts.ready});
      await page.screenshot({path:join(process.env.CALIBRATION_SHOTS,path.replaceAll("/","_")+".png"),animations:"disabled"});
    }
    assert.ok(requests.every(({body})=>!!body.precalibrate || !!body.cancelCalibration),"Unexpected job");
    assert.deepEqual(errors,[]);
    console.log("PASS",path,signedIn?"connected":"expired",preparations().length,"preparations");
  } finally {gate.resolve();await page.close();}
}
try {
  if(process.argv[3]==="audit"){
    await exercise("/",async(page,preps,requests)=>{
      await expect(page.getByRole("tab",{name:"Talents",exact:true})).toHaveAttribute("aria-selected","true");
      await expect.poll(()=>preps().length).toBe(1);
      expect(preps()[0].body.characterSlug).toBe(retail.id);
      await page.getByRole("tab",{name:"Gear finder",exact:true}).click();
      await expect(page.getByRole("tab",{name:/Auction/})).toBeVisible({timeout:40000});
      await page.clock.runFor(1900);
      assert.equal(requests.length,1,"Opening a lazy picker must preserve the pending baseline");
      await page.evaluate(()=>{
        Object.defineProperty(document,"visibilityState",{configurable:true,value:"hidden"});
        document.dispatchEvent(new Event("visibilitychange"));
      });
      await expect.poll(()=>requests[1]?.body.cancelCalibration).toBe(preps()[0].body.precalibrate);
      await page.clock.runFor(2000);
      assert.equal(preps().length,1);
    });
  } else {
    await exercise("/ru/account/retail",async(page,preps)=>{
      await expect.poll(()=>preps().length,{timeout:16000}).toBe(1);
      const {p,body}=preps()[0];
      assert.equal(p,plans);
      const {precalibrate,...input}=body;
      assert.deepEqual(input,{characterSlug:retail.id,locale:"ru",scenario:"single-target",fightLengthSeconds:120,targets:1});
    });
    await exercise("/account/forever/characters/"+imports[1].id,async(page,preps,requests)=>{
      await expect.poll(()=>preps().length,{timeout:16000}).toBe(1);
      const {p,body}=preps()[0];
      assert.equal(p,endpoint);
      assert.equal(body.house,113);
      assert.deepEqual(body.profile,profiles[1]);
      assert.ok(!body.inventory && !body.slots);
      await page.getByRole("link",{name:"Gear finder",exact:true}).click();
      const house=page.getByRole("combobox",{name:/EU .* Normal/});
      await expect(house).toHaveValue("113",{timeout:20000});
      await page.clock.runFor(1500);
      assert.equal(requests.length,1,"Selecting the same character must keep the original lease");
      await page.getByRole("combobox",{name:"Main encounter"}).selectOption("aoe");
      await expect.poll(()=>preps().length).toBe(2);
      assert.equal(requests[1].body.cancelCalibration,body.precalibrate);
      assert.equal(requests[2].body.encounter.scenario,"aoe");
      assert.notEqual(requests[2].body.precalibrate,body.precalibrate);
      assert.deepEqual(requests[2].body.profile,profiles[1]);
    },{mobile:true});
    await exercise("/ru/account/forever",async(page,preps,requests)=>{
      await expect.poll(()=>preps().length,{timeout:16000}).toBe(1);
      assert.equal(preps()[0].body.house,111);
      assert.deepEqual(preps()[0].body.profile,profiles[0]);
      await page.getByRole("link",{name:"Сменить персонажа",exact:false}).first().click();
      await expect.poll(()=>requests[1]?.body.cancelCalibration).toBe(preps()[0].body.precalibrate);
      await page.clock.runFor(2000);
      assert.equal(preps().length,1);
    });
    await exercise("/account/forever",async(page,preps)=>{
      await expect(page.getByRole("heading",{level:1,name:"Fixture0"})).toBeVisible({timeout:12000});
      await page.clock.runFor(1800);
      assert.equal(preps().length,0);
    },{mobile:true,signedIn:false});
  }
}finally{await browser.close();}
