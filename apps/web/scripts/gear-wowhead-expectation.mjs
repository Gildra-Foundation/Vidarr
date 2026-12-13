import assert from "node:assert/strict";

export async function checkWowhead(job,rate,times,lang){
  const href="https://www.wowhead.com/forever/item=13960/heart-of-the-fiend";
  const [change]=job.bestDps.changes;
  assert.equal(change.item.id,13960);
  assert.equal(change.sources[0].npcId,10506);
  assert.deepEqual(job.observedRates,{scholomance:{source:"scholomance",samples:{},wowhead:{"10506/13960":{href,percent:18.96}}}});
  const label="Wowhead · "+(lang==="ru"?"18,96":"18.96")+"%";
  assert.equal(await rate.innerText(),label);
  assert.equal(await rate.getAttribute("aria-label"),label);
  assert.equal(await rate.getAttribute("href"),href);
  await times.locator("summary").press("Enter");
  assert.equal(await times.locator("li a").innerText(),label);
  assert.equal(await times.locator("li a").getAttribute("href"),href);
  assert.equal(await times.locator("[data-drop-counts],[data-drop-interval],li b").count(),0);
  await times.locator("input").fill("10");
  const estimate=await times.locator("li b").innerText();
  assert(estimate.includes(lang==="ru"?"52,7":"52.7"));
  await times.locator("input").fill("20");
  const doubled=await times.locator("li b").innerText();
  assert(doubled.includes(lang==="ru"?"105,5":"105.5"));
  await times.locator("input").fill("10");
  return {label,estimate,observed:{npc:10506,item:13960,provider:"Wowhead",percent:18.96,href,minutesForTen:52.7,minutesForTwenty:105.5}};
}
