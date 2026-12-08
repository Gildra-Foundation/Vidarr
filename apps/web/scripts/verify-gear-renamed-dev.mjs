// Confirm a restored drop as an upgrade and another as the worn item, using full DEV searches.
import assert from "node:assert/strict";
import {readFileSync,writeFileSync} from "node:fs";
import {join} from "node:path";
import {gunzipSync} from "node:zlib";
import {chromium} from "playwright";

const output=process.argv[2];
assert(output,"Specify an existing evidence directory");
const origin="https://dev.wowarcana.com",endpoint=origin+"/api/wow/forever/auction";
const file=new URL("../../../scripts/forever-auction/reference/controls.json.gz",import.meta.url);
const profiles=JSON.parse(gunzipSync(readFileSync(file)));
const browser=await chromium.launch();
const controls=[
  {spec:"druid-balance",slot:1,location:"stratholme",old:6723,item:22403,name:"Nacreous Shell Necklace",icon:133297},
  {spec:"rogue-combat",slot:14,location:"blackrock-spire",old:12709,item:12709,name:"Pip's Skinner",icon:135343},
];
const report=[];
try{
  for(const {spec,slot,location,old,item,name,icon} of controls){
    const context=await browser.newContext({reducedMotion:"reduce"}),api=context.request;
    assert(!(await (await api.get(endpoint)).json()).latest);
    const profile=profiles[spec];
    profile.raid.parties[0].players[0].equipment.items[slot]={id:old};
    const post=await api.post(endpoint,{headers:{Origin:origin},data:{profile,source:"loot",mode:"full",locations:[location],slots:[slot]}});
    assert.equal(post.status(),202);
    const {id}=await post.json();
    let job;
    const end=Date.now()+720000;
    do{
      await new Promise(resolve=>setTimeout(resolve,2000));
      const response=await api.get(endpoint+"?id="+id);
      assert(response.ok());
      job=await response.json();
    }while(["queued","running"].includes(job.state)&&Date.now()<end);
    assert.equal(job.state,"done");
    assert.equal(job.domainExhausted,true);
    assert.deepEqual(job.slots,[slot]);
    const winner=job.bestDps;
    assert.equal(winner.changes.length,1);
    assert(winner.gain>1.96*winner.gainStandardError&&winner.copper===0);
    const [change]=winner.changes;
    console.log(spec,change.oldItem.id,change.item.id,winner.gain);
    assert.equal(change.oldItem.id,old);
    assert.equal(change.acquisition,"loot");
    assert.equal(change.sources[0].location,location);
    assert.equal(job.records[item].name.en,name);
    assert.equal(job.records[item].localIcon,"/images/wow/forever/icons/"+icon+".webp");
    if(slot===1){
      assert.equal(change.item.id,item);
      assert.equal(change.sources[0].npcId,10997);
      assert.equal(change.sources[0].evidence,"https://azeroth.wiki/forever/items/nacreous-shell-necklace");
      assert.deepEqual(job.observedRates.stratholme.samples["10997/22403"],[17.9,2173,4]);
    }
    const views=[];
    for(const lang of ["ru","en"])for(const width of [390,1440]){
      const page=await context.newPage(),errors=[];
      page.on("pageerror",error=>errors.push(error.message));
      await page.setViewportSize({width,height:width===390?844:960});
      await page.goto(origin+(lang==="ru"?"/ru":"")+"/wow/forever/auction",{waitUntil:"domcontentloaded"});
      if(!views.length)await page.getByRole("button",{name:"Отклонить"}).click({timeout:20000});
      const result=page.locator("#auction-results");
      const image=result.getByRole("img",{name,exact:true});
      await image.waitFor({timeout:30000});
      await image.locator("img").evaluate(async(img,id)=>{
        await img.decode();
        if(!img.naturalWidth||!decodeURIComponent(img.currentSrc).includes("/"+id+".webp"))throw Error("Incorrect local art");
      },icon);
      if(slot===1){
        assert((await result.innerText()).includes(lang==="ru"?"Мастер-канонир Вилли":"Cannon Master Willey"));
        assert.equal(await result.locator("[data-drop-rate]").innerText(),(17.9).toLocaleString(lang)+"%");
      }
      await page.evaluate(()=>document.fonts.ready);
      await image.hover();
      const tooltip=page.getByText(name,{exact:true}).filter({visible:true}).first();
      await tooltip.waitFor({timeout:10000});
      await result.screenshot({path:join(output,"forever-renamed-"+item+"-"+lang+"-"+width+".png")});
      await page.mouse.move(1,1);
      await page.keyboard.press("Escape");
      await tooltip.waitFor({state:"hidden",timeout:6000});
      const overflow=await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
      assert.equal(overflow,0);
      assert.deepEqual(errors,[]);
      views.push({lang,width,overflow,errors,tooltip:true,icon});
      await page.close();
    }
    report.push({spec,item,name,views,...Object.fromEntries(["mode","domainSize","visited","scored","simulationFights","domainExhausted","engineRevision","revision","slots","locations","baselineDps","bestDps","observedRates"].map(k=>[k,job[k]]))});
    await context.close();
  }
  writeFileSync(join(output,"forever-renamed-ui.json"),JSON.stringify(report,null,2)+"\n");
  console.log("PASS");
}finally{await browser.close();}
