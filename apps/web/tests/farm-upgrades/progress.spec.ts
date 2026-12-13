import {randomUUID} from "node:crypto";
import {expect,test,type Page} from "playwright/test";

// Only delay the real loopback response. The encrypted store, optimistic
// concurrency and session boundary must all run through the API.
async function holdRead(page:Page){
  let release!:()=>void,started!:()=>void;
  const gate=new Promise<void>(resolve=>release=resolve);
  const pending=new Promise<void>(resolve=>started=resolve);
  await page.route("**/api/wow/gear-progress",async route=>{
    const response=await route.fetch();
    expect(response.ok()).toBe(true);
    started();
    await gate;
    await route.fulfill({response}).catch(()=>{}); // Refresh can be aborted by a write.
  },{times:1});
  return {pending,release};
}

test("progress keeps edits during focus refresh in both editions",async({page})=>{
  await page.setExtraHTTPHeaders({"x-fixture-user":randomUUID()});
  await page.goto("/progress");
  const result=page.locator("output");
  for(const edition of ["retail","forever"]){
    if(edition==="forever")await page.getByText("Edition",{exact:true}).click();
    for(const action of ["Obtained","Visit"]){
      const button=page.getByRole("button",{name:action});
      await expect(button).toBeEnabled();
      const hold=await holdRead(page);
      try {
        await page.evaluate(()=>window.dispatchEvent(new Event("focus")));
        await hold.pending;
        await button.click({timeout:3000});
      } finally {hold.release();}
      await expect(result).toHaveText(edition+"/a/130/"+(action==="Visit"?1:0)+"/ok");
      await expect(button).toBeEnabled();
    }
    await page.getByText("Character",{exact:true}).click();
    await expect(result).toHaveText(edition+"/b//0/ok");
    await expect(page.getByText("Visit",{exact:true})).toBeEnabled();
    await page.getByText("Character",{exact:true}).click();
    await expect(result).toHaveText(edition+"/a/130/1/ok");
  }
});

test("progress hides prior edition while the next account or profile loads",async({page})=>{
  await page.setExtraHTTPHeaders({"x-fixture-user":randomUUID()});
  await page.goto("/progress");
  const button=page.getByRole("button",{name:"Obtained"});
  await button.click();
  await expect(button).toBeEnabled();
  await expect(page.locator("output")).toHaveText("retail/a/130/0/ok");
  const hold=await holdRead(page);
  try{
    await page.getByText("Edition",{exact:true}).click();
    await hold.pending;
    await expect(page.locator("output")).toHaveText("forever/a//0/ok",{timeout:2000});
    await expect(button).toBeDisabled();
  } finally {hold.release();}
  await expect(button).toBeEnabled();
  await page.setExtraHTTPHeaders({"x-fixture-user":randomUUID()});
  await page.getByText("Edition",{exact:true}).click();
  await expect(button).toBeEnabled();
  await expect(page.locator("output")).toHaveText("retail/a//0/ok");
});

test("progress keeps a concurrent device change when a refresh is interrupted",async({page})=>{
  const headers={"x-fixture-user":randomUUID()};
  await page.setExtraHTTPHeaders(headers);
  await page.goto("/progress");
  const button=page.getByRole("button",{name:"Obtained"});
  await expect(button).toBeEnabled();
  const hold=await holdRead(page);
  const api="/api/wow/gear-progress";
  const data={edition:"retail",profile:"a"};
  try{
    await page.evaluate(()=>window.dispatchEvent(new Event("focus")));
    await hold.pending;
    const {version}=await (await page.request.post(api,{headers,data})).json();
    const update=await page.request.post(api,{headers,data:{...data,version,id:14,obtained:true}});
    expect(update.ok()).toBe(true);
    await button.click({timeout:3000});
    await expect(page.locator("output")).toHaveText("retail/a/14/0/failed");
  } finally {hold.release();}
  await button.click();
  await expect(button).toBeEnabled();
  await expect(page.locator("output")).toHaveText("retail/a/14,130/0/ok");
  const saved=await (await page.request.post(api,{headers,data})).json();
  expect(saved.done).toEqual([14,130]);
});
