// Confirm the public DEV roster independently of any future loot evidence.
import assert from "node:assert/strict";
import {readFileSync,writeFileSync,mkdirSync} from "node:fs";
import {join} from "node:path";
import {chromium} from "playwright";

const output=process.argv[2];
assert(output,"Specify an output directory");
mkdirSync(output,{recursive:true});
const source=new URL("../../../scripts/forever-auction/raid-evidence.json",import.meta.url);
const raids=JSON.parse(readFileSync(source,"utf8"));
const browser=await chromium.launch();
const origin="https://dev.wowarcana.com",rows=[];
try{
  for(const lang of ["ru","en"])for(const width of [390,1440]){
    const page=await browser.newPage({viewport:{width,height:width===390?844:960},reducedMotion:"reduce"});
    const errors=[];
    page.on("pageerror",error=>errors.push(error.message));
    const url=origin+(lang==="ru"?"/ru":"")+"/wow/forever/raids";
    const response=await page.goto(url,{waitUntil:"domcontentloaded"});
    assert.equal(response.status(),200);
    assert.equal(page.url(),url);
    await page.getByRole("button",{name:lang==="ru"?"Отклонить":"Decline"}).click({timeout:15000});
    const names={};
    for(const [slug,raid] of Object.entries(raids)){
      const link=page.locator("li#"+slug+" article a");
      assert.equal(await link.getAttribute("href"),new URL(url).pathname+"/"+slug);
      // A non-default deep link proves the journal has hydrated before the first input.
      const linked=raid.encounters.length>1 ? 1 : 0;
      const guide=await page.goto(url+"/"+slug+"?boss="+(linked+1)+"#route",{waitUntil:"domcontentloaded"});
      assert.equal(guide.status(),200);
      const active=page.locator("#raid-boss [data-encounter]");
      await active.waitFor();
      await page.waitForFunction(name=>document.querySelector("#raid-boss [data-encounter]")?.dataset.encounter===name,raid.encounters[linked]);
      names[slug]=[];
      for(const [index,boss] of raid.encounters.entries()){
        if(raid.encounters.length>1){
          if(width===390)await page.locator("#raid-encounter").selectOption(String(index));
          else await page.locator('[aria-controls="raid-boss"][data-raid-index="'+index+'"]').click();
        }
        await page.waitForFunction(name=>document.querySelector("#raid-boss [data-encounter]")?.dataset.encounter===name,boss);
        names[slug].push(await active.getAttribute("data-encounter"));
      }
      assert.deepEqual(names[slug],raid.encounters);
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0);
      await page.goto(url,{waitUntil:"domcontentloaded"});
    }
    const overflow=await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
    assert.equal(overflow,0);
    assert.deepEqual(errors,[]);
    // The fixed DEV badge can obscure the first name in a full-page crop.
    // After checking the actual viewport, leave room below the card for it.
    const card=page.locator("li#barrow-deeps article");
    const bounds=await card.boundingBox();
    assert(bounds);
    await page.setViewportSize({width,height:Math.ceil(bounds.y+bounds.height+100)});
    const box=await card.boundingBox();
    assert(box);
    await page.screenshot({fullPage:true,clip:box,path:join(output,"forever-roster-"+lang+"-"+width+".png")});
    rows.push({lang,width,names,errors,overflow});
    await page.close();
  }
  writeFileSync(join(output,"forever-roster-dev.json"),JSON.stringify({origin,rows},null,2)+"\n");
  console.log("PASS all 22 encounter names and three DEV raid lists in four views");
}finally{
  await browser.close();
}
