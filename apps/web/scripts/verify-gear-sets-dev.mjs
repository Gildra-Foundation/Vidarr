// One DEV search per equipment state. Never persist authentication or imported profiles.
import assert from "node:assert/strict";
import {mkdirSync,readFileSync,writeFileSync} from "node:fs";
import {join} from "node:path";
import {gunzipSync} from "node:zlib";
import {chromium} from "playwright";

const output=process.argv[2];
const hunter=process.argv.includes("--hunter");
const {spec,index,location,item,other,slot,prefix}=hunter
  ? {spec:"hunter-marksmanship",index:8,location:"wailing-caverns",item:10410,other:6473,slot:"legs",prefix:"forever-hunter"}
  : {spec:"mage-fire",index:5,location:"scholomance",item:14629,other:14626,slot:"wrist",prefix:"forever-set"};
assert(output,"Specify an output directory");
mkdirSync(output,{recursive:true});
const host="https://dev.wowarcana.com",endpoint=host+"/api/wow/forever/auction";
const file=new URL("../../../scripts/forever-auction/reference/controls.json.gz",import.meta.url);
const browser=await chromium.launch();
const reports=[];
try {
  for(const companion of [false,true]){
    const context=await browser.newContext({reducedMotion:"reduce"}),api=context.request;
    const profile=JSON.parse(gunzipSync(readFileSync(file)))[spec];
    // Match market_jobs.demos including the profession required by Robe of the Archmage.
    if(!hunter)Object.assign(profile.raid.parties[0].players[0],{profession1:"Engineering",profession2:"Tailoring"});
    const gear=profile.raid.parties[0].players[0].equipment.items;
    gear[index]={};
    if(companion)gear[4]={id:other};
    const options=await (await api.get(endpoint)).json();
    assert(!options.signedIn&&!options.latest&&!options.saved.length);
    const post=await api.post(endpoint,{headers:{Origin:host},
      data:{profile,source:"loot",mode:"full",slots:[index],locations:[location]}});
    assert.equal(post.status(),202,post.ok()?undefined:(await post.json()).error);
    const {id}=await post.json(),query=endpoint+"?id="+encodeURIComponent(id);
    const guest=await browser.newContext();
    assert((await guest.request.get(endpoint)).ok());
    assert.equal((await guest.request.get(query)).status(),404);
    await guest.close();
    let job;
    const deadline=Date.now()+600000;
    do{
      const reply=await api.get(query);
      assert(reply.ok());
      job=await reply.json();
      if(job.state==="done")break;
      assert(["queued","running"].includes(job.state));
      await new Promise(resolve=>setTimeout(resolve,2000));
    }while(Date.now()<deadline);
    assert.equal(job.state,"done");
    assert.deepEqual(job.slots,[index]);
    assert.deepEqual(job.locations,[location]);
    assert.equal(job.source,"loot");
    assert(job.domainExhausted&&job.bestDps.changes.length===1);
    assert.deepEqual(job.bestDps.changes[0].item,{id:item});
    assert.deepEqual(job.bestDps.changes[0].oldItem,{});
    if(companion)assert.deepEqual(job.native,{unsupported:true});
    else assert.deepEqual(job.native.changes,{[slot]:item});
    const rows=[];
    for(const lang of ["ru","en"])for(const width of [390,1440]){
      const page=await context.newPage(),errors=[];
      page.on("pageerror",error=>errors.push(error.message));
      await page.setViewportSize({width,height:width===390?844:960});
      await page.goto(host+(lang==="ru"?"/ru":"")+"/wow/forever/auction",{waitUntil:"domcontentloaded"});
      if(!rows.length)await page.getByRole("button",{name:"Отклонить"}).click({timeout:15000});
      const result=page.locator("#auction-results"),view=result.locator('[data-native-check="dps"]');
      await view.waitFor({timeout:30000});
      assert.equal(await view.getAttribute("open"),null);
      await view.locator("summary").press("Enter");
      const content=await view.innerText(),fmt=n=>n.toLocaleString(lang,{maximumFractionDigits:2});
      const n=job.native;
      const line=companion?(lang==="ru"?"На этом примере замену воспроизвести нельзя.":"This preset cannot reproduce the swap."):
        fmt(n.baseline)+" → "+fmt(n.dps)+" DPS · Δ "+fmt(n.gain)+" ± "+fmt(n.standardError);
      assert(content.includes(line));
      assert.equal(content.includes("DPS · Δ"),!companion);
      await page.evaluate(()=>document.fonts.ready.then(()=>window.scrollTo({top:0,behavior:"instant"})));
      const bosses=lang==="ru"?hunter?["Лорд Кобран"]:["Леди Иллюсия Баров","Лорд Алексей Баров","Инструктор Коварница",
        "Равениан","Сказитель Полкелт","Доктор Теолен Крастинов"]:job.bestDps.changes[0].sources.map(s=>s.boss);
      const text=await result.innerText();
      for(const name of bosses)assert(text.includes(name),name);
      const table=result.locator("table").filter({hasText:lang==="ru"?"Быстрый и полный подбор":"Quick vs. full search"});
      const headings=await table.locator("thead th").allTextContents();
      assert.deepEqual(headings,lang==="ru"?["Режим","Быстрый","Полный"]:["Search","Quick","Full"]);
      const matrix=await table.locator("tbody tr").evaluateAll(rows=>rows.map(r=>Array.from(r.cells).slice(1).map(c=>c.textContent)));
      const scores=[job.quickComparison,job];
      assert.deepEqual(matrix,[scores.map(r=>fmt(r.scored)),scores.map(r=>fmt(r.bestDps.dps)),["0","0"],["—","—"]]);
      const clipped=await table.evaluate(el=>{
        const parent=el.parentElement;
        if(parent.scrollWidth>parent.clientWidth)return true;
        return Array.from(el.querySelectorAll("th, td")).some(cell=>{
          const style=getComputedStyle(cell);
          if(style.overflowWrap==="anywhere"||cell.scrollWidth>cell.clientWidth)return true;
          if(cell.scope==="row")return false;
          const range=document.createRange();
          range.selectNodeContents(cell);
          return range.getClientRects().length!==1;
        });
      });
      assert.equal(clipped,false);
      const overflow=await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
      assert.equal(overflow,0);
      assert.equal(await view.evaluate(el=>el.scrollWidth-el.clientWidth),0);
      const box=await result.boundingBox();
      assert(box&&box.y>100);
      const state=companion?"pair":"single";
      await page.screenshot({fullPage:true,clip:box,path:join(output,prefix+"-"+state+"-"+lang+"-"+width+".png")});
      assert.deepEqual(errors,[]);
      rows.push({lang,width,overflow,errors,line,bosses,headings,matrix,clipped});
      await page.close();
    }
    const fields=["source","engine","engineRevision","revision","mode","slots","budgetCopper","baselineDps",
      "bestDps","native","scored","simulationFights","locations","domainExhausted"];
    reports.push({...(hunter?{spec}:{}),companion:companion?other:null,foreignGuestHTTP:404,rows,
      ...Object.fromEntries(fields.map(k=>[k,job[k]]))});
    console.log("PASS",companion?"pair":"single",job.bestDps.gain,job.native.gain??"unsupported");
    await context.close();
  }
  writeFileSync(join(output,prefix+"-dev.json"),JSON.stringify(reports,null,2)+"\n");
}finally{
  await browser.close();
}
