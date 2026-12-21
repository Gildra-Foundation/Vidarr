// Bundle the real picker components, with no Next server or network traffic.
import {execFileSync} from "node:child_process";
import {existsSync,mkdtempSync,readFileSync,rmSync} from "node:fs";
import {join,resolve,sep} from "node:path";
import {tmpdir} from "node:os";
import {fileURLToPath} from "node:url";

export function offlinePicker(binary,fixtureSource){
  const root=fileURLToPath(new URL("../",import.meta.url));
  const folder=mkdtempSync(join(tmpdir(),"gildra-picker-"));
  const clean=()=>rmSync(folder,{recursive:true,force:true});
  const fixture=fixtureSource??readFileSync(new URL("./retail-combat-fixture.tsx.txt",import.meta.url),"utf8");
  try{
    execFileSync(binary,["--bundle","--loader=tsx","--jsx=automatic","--alias:@=.",
      "--external:/brand/*","--external:/assets/*","--external:/fonts/*","--external:/images/*","--define:process.env.NODE_ENV=\"production\"","--define:process.env={}",
      "--outfile="+join(folder,"picker.js")],{
      cwd:root,timeout:60000,stdio:["pipe","ignore","inherit"],
      input:fixture+`
        import "./app/globals.css";
        import {createRoot} from "react-dom/client";
        Page({searchParams: Promise.resolve(Object.fromEntries(new URLSearchParams(location.search)))})
          .then(element=>createRoot(document.getElementById("root")).render(element));
      `});
  }catch(error){clean();throw error;}
  return {
    clean,
    async serve(page,origin){
      await page.route("**/*",route=>{
        const url=new URL(route.request().url());
        if(url.origin!==origin)return route.abort();
        if(route.request().isNavigationRequest())return route.fulfill({contentType:"text/html",body:
          '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><link rel="stylesheet" href="/picker.css"><div id="root"></div><script src="/picker.js"></script>'});
        if(["/picker.css","/picker.js"].includes(url.pathname))return route.fulfill({path:join(folder,url.pathname)});
        const assets=join(root,"public");
        const path=resolve(assets,"."+url.pathname);
        return path.startsWith(assets+sep)&&existsSync(path)?route.fulfill({path}):route.fulfill({status:404});
      });
    }
  };
}
