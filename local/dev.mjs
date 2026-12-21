// Rebuild the browser independently so editing a component does not cancel simulations.
import {spawn} from "node:child_process";
import {watch} from "node:fs";
import {resolve} from "node:path";
import {buildUI,buildRoutes} from "./build.mjs";

let worker, timer, restart=false, pending=Promise.resolve();
async function launch(){
  if(worker && worker.exitCode===null && !worker.signalCode){
    const exit=new Promise(ok=>worker.once("exit",ok));
    worker.kill();
    await exit;
  }
  worker=spawn(process.execPath,["--env-file-if-exists=.env.local","local/server.mjs"],{stdio:"inherit"});
}
await launch();
process.on("exit",()=>worker?.kill());
for(const signal of ["SIGINT","SIGTERM"]) process.on(signal,()=>process.exit());
for(const dir of ["apps/web","packages/atlas-ui","packages/game-data","local","scripts/forever-auction"]){
  watch(resolve(dir),{recursive:true},(_,file)=>{
    if(!file || /node_modules|__pycache__/.test(file) || !/\.(tsx?|mjs|css|py|json|html)$/.test(file))return;
    if(!file.includes("components/") && !dir.includes("atlas-ui") && !/\.(css|tsx|html)$/.test(file)) restart=true;
    clearTimeout(timer);
    timer=setTimeout(()=>{
      const server=restart;restart=false;
      pending=pending.then(async()=>{
        await buildUI();
        if(server){await buildRoutes();await launch()}
        console.log("Vidarr • сборка обновлена, обновите страницу");
      }).catch(e=>console.error(e.message));
    },250);
  });
}
