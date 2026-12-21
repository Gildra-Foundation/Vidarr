// Real editor, POST handler and encrypted storage. The test substitutes only the account.
import {registerHooks} from "node:module";
import {randomUUID} from "node:crypto";
import {mkdtempSync,rmSync} from "node:fs";
import {join} from "node:path";
import {tmpdir} from "node:os";
import {chromium} from "playwright-core";
import assert from "node:assert/strict";
import {offlinePicker} from "./retail-combat-offline.mjs";

const origin="http://127.0.0.1:3281";
const offline=offlinePicker(process.env.QA_ESBUILD,`
  import {useState} from "react";
  import {CombatEditor} from "@/components/wow/shared/combat/CombatEditor";
  function Fixture({ru}){
    const [character,switchTo]=useState("main");
    const [setup,change]=useState({});
    return <>
      <button id="switch" onClick={()=>{switchTo(character==="main"?"alt":"main");change({});}}>Switch</button>
      <CombatEditor edition="retail" character={character} signedIn ru={ru} {...setup} onChange={change}/>
    </>;
  }
  export default async function Page({searchParams}){
    return <Fixture ru={(await searchParams).lang==="ru"}/>;
  }
`);
const dir=mkdtempSync(join(tmpdir(),"profile-tabs-"));
process.env.GILDRA_AUCTION_STATE_DIR=dir;
process.env.AUTH_SECRET=randomUUID();
const hooks=registerHooks({resolve(name,context,next){
  if(name==="@/auth")return {shortCircuit:true,url:"data:text/javascript,"+encodeURIComponent(
    'export async function auth(){return {battleNetAccessToken:"fixture",farmAccount:"fixture"}}')};
  return next(name,context);
}});
let browser;
try{
  const {POST}=await import("../app/api/wow/gear-profiles/route.ts");
  browser=await chromium.launch();
  const context=await browser.newContext();
  const errors=[];
  async function tab(ru){
    const page=await context.newPage();
    page.setDefaultTimeout(5000);
    page.on("pageerror",e=>errors.push(e.message));
    await page.setViewportSize({width:ru?390:1440,height:900});
    await offline.serve(page,origin);
    await page.route("**/api/wow/gear-profiles",async route=>{
      const req=route.request();
      const res=await POST(new Request(req.url(),{method:"POST",headers:{"content-type":"application/json",origin,host:new URL(origin).host},body:req.postData()}));
      await route.fulfill({status:res.status,json:await res.json()});
    });
    await page.goto(origin+"?lang="+(ru?"ru":"en"));
    const toggle=page.locator("summary").first();
    await toggle.click();
    const profile=page.getByRole("combobox",{name:ru?"Профиль":"Profile",exact:true});
    const name=page.getByRole("textbox",{name:ru?"Название профиля":"Profile name"});
    await name.waitFor();
    async function save(expected=200){
      const response=page.waitForResponse(r=>r.url().endsWith("/gear-profiles")&&r.request().postDataJSON().action==="save");
      await page.getByRole("button",{name:ru?"Сохранить":"Save",exact:true}).click();
      assert.equal((await response).status(),expected);
      await page.waitForFunction(()=>!document.querySelector("fieldset[disabled]"));
    }
    return {page,toggle,profile,name,save};
  }
  const a=await tab(false);
  await a.page.getByRole("button",{name:"Priorities",exact:true}).click();
  const delay=a.page.getByRole("combobox",{name:/Mean queue delay/});
  assert.equal(await delay.inputValue(),"");
  await delay.selectOption("150");
  const travel=a.page.getByRole("combobox",{name:/Event at 10 s/});
  assert.equal(await travel.inputValue(),"");
  await travel.selectOption("28");
  await a.name.fill("Fury");
  await a.save();
  const id=await a.profile.inputValue();
  assert.ok(id);
  const b=await tab(true);
  await b.profile.selectOption(id);
  const restoredLag=b.page.getByRole("combobox",{name:/Средняя задержка очереди/});
  assert.equal(await restoredLag.inputValue(),"150");
  const restoredMovement=b.page.getByRole("combobox",{name:/Событие на 10-й секунде/});
  assert.equal(await restoredMovement.inputValue(),"28");
  await restoredMovement.selectOption("immune-6");
  await b.page.getByText(/Персонаж ждёт эту цель/).waitFor();
  await b.name.fill("Черновик");
  await b.toggle.click();
  await b.name.waitFor({state:"hidden"});
  await b.page.waitForFunction(()=>document.querySelector("fieldset[disabled]"));
  const refreshed=b.page.waitForResponse(r=>r.url().endsWith("/gear-profiles")&&r.request().postDataJSON().action==="list");
  await b.toggle.click();
  await refreshed;
  assert.equal(await b.name.inputValue(),"Черновик");
  assert.equal(await b.profile.inputValue(),id);
  await a.name.fill("Changed");
  await a.save();
  await b.save(409);
  await b.page.getByText(/другой вкладке/).waitFor();
  assert.equal(await b.name.inputValue(),"Черновик");
  assert.equal(await b.profile.inputValue(),"");
  await b.save();
  assert.notEqual(await b.profile.inputValue(),id);
  await b.profile.selectOption({label:"Changed"});
  assert.equal(await b.name.inputValue(),"Changed");
  await b.page.locator("#switch").click();
  await b.page.waitForFunction(()=>document.querySelector("select")?.options.length===1);
  assert.equal(await b.name.inputValue(),"");
  await b.page.locator("#switch").click();
  await b.profile.selectOption({label:"Черновик"});
  assert.equal(await b.name.inputValue(),"Черновик");
  await b.name.fill("Ещё один черновик");
  await b.toggle.click();
  await b.page.waitForFunction(()=>document.querySelector("fieldset[disabled]"));
  await a.page.reload();
  await a.toggle.click();
  await a.profile.selectOption({label:"Черновик"});
  assert.equal(await travel.inputValue(),"immune-6");
  await a.page.getByText(/you wait for that target/).waitFor();
  await a.name.fill("Newer");
  await a.save();
  await b.toggle.click();
  await b.page.getByText(/другой вкладке/).waitFor();
  assert.equal(await b.profile.inputValue(),"");
  assert.equal(await b.name.inputValue(),"Ещё один черновик");
  await b.profile.selectOption({label:"Newer"});
  assert.equal(await b.name.inputValue(),"Newer");
  assert.equal(await restoredMovement.inputValue(),"immune-6");
  await restoredMovement.selectOption("28");
  assert.equal(await restoredMovement.inputValue(),"28");
  assert.equal(await restoredLag.inputValue(),"150");
  await restoredLag.selectOption("");
  assert.equal(await restoredLag.inputValue(),"");
  await restoredMovement.selectOption("");
  assert.equal(await restoredMovement.inputValue(),"");
  assert.ok(await b.page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  assert.deepEqual(errors,[]);
  console.log("RU/EN draft, collapse, conflicting update, separate save and character switch OK");
}finally{
  await browser?.close();
  hooks.deregister();
  offline.clean();
  rmSync(dir,{recursive:true,force:true});
}
