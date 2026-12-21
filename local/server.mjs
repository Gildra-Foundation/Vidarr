import {connectDev} from "./gildra-dev.mjs";
import {createServer} from "node:http";
import {createInterface} from "node:readline";
import {readFileSync,existsSync,mkdirSync,writeFileSync,realpathSync} from "node:fs";
import {randomBytes} from "node:crypto";
import {spawn} from "node:child_process";
import {resolve,extname} from "node:path";
import {gunzipSync} from "node:zlib";

process.umask(0o077);
const env=process.env, port=Number(env.PORT||4173);
const dir=resolve(".artifacts"), state=env.VIDARR_STATE||resolve(dir,env.VIDARR_MARKET||env.VIDARR_FOREVER_MARKET?"file-state":"state");
mkdirSync(resolve(state,"forever"),{recursive:true});
const secret=resolve(state,"secret");
if(!existsSync(secret)) writeFileSync(secret,randomBytes(32).toString("hex"),{flag:"wx"});
env.AUTH_SECRET=readFileSync(secret,"utf8");
env.GILDRA_AUCTION_STATE_DIR=state;
env.GILDRA_GEAR_WASM ||= resolve("standalone/gear.wasm");
env.API_INTERNAL_URL=env.VIDARR_CATALOG_URL||"http://catalog.local";
const tokenSocket=env.VIDARR_GILDRA_DEV==="1" ? await connectDev() : undefined;
const live=!!tokenSocket || !!(env.BATTLENET_CLIENT_ID && env.BATTLENET_CLIENT_SECRET);
const children=[];
function stop(){
  for(const child of children) if(child.exitCode===null) child.kill();
}
process.on("exit",stop);
for(const sig of ["SIGINT","SIGTERM"]) process.on(sig,()=>process.exit());
async function start(cmd,args,settings){
  const child=spawn(cmd,args,{env:settings,stdio:["pipe","pipe","inherit"]});
  children.push(child);
  child.on("exit",code=>{console.error(cmd,"stopped",code);process.exit(1)});
  const lines=createInterface({input:child.stdout});
  const [number]=await Promise.race([
    new Promise((ok,fail)=>{lines.once("line",v=>ok([v]));child.once("error",fail)}),
    new Promise((_,fail)=>setTimeout(()=>fail(Error("Worker timeout")),60000).unref())
  ]);
  if(!/^\d+$/.test(number)) throw Error("Invalid worker port");
  return "http://127.0.0.1:"+number;
}
const engineKey=randomBytes(32).toString("hex");
const profiles=env.SIMC_PROFILE_DIR||resolve(dir,"profiles");
const simc=env.SIMC_BINARY||env.SIMC||resolve(dir,"simc");
const role=env.SIMC_ROLE_BINARY||resolve(dir,"simc-role");
const base={PATH:env.PATH,HOME:env.HOME,LANG:"C.UTF-8"};
env.ROTATION_WORKER_URL="";
if(existsSync(simc)){
  env.ROTATION_WORKER_URL=await start(resolve(dir,"gear-engine"),[],{...base,GEAR_ENGINE_KEY:engineKey,
    SIMC_BINARY:resolve(simc),SIMC_ROLE_BINARY:existsSync(role)?resolve(role):"",
    SIMC_PROFILE_DIR:resolve(profiles),SIMC_FURY_PROFILE:resolve(profiles,"MID2_Warrior_Fury.simc")});
}
env.FOREVER_AUCTION_URL="";
const database=env.FOREVER_DB||resolve(dir,"db.json");
if(existsSync(database)){
  const market=env.VIDARR_FOREVER_MARKET;
  if(market && (!/^[1-9]\d*$/.test(env.VIDARR_HOUSE||"") || !/^[123]$/.test(env.VIDARR_FACTION||"")))
    throw Error("Set VIDARR_HOUSE and VIDARR_FACTION for the local market");
  env.FOREVER_AUCTION_URL=await start(env.PYTHON||"python3",["-B","scripts/forever-auction/serve_market.py"],{
    ...base,VIDARR_TOKEN_SOCKET:tokenSocket,VIDARR_LOCAL:"1",FOREVER_STATE:resolve(state,"forever"),FOREVER_DATABASE:resolve(database),
    GILDRA_GEAR_LIBRARY:env.GILDRA_GEAR_LIBRARY||resolve(dir,"libgear.so"),GILDRA_GEAR_REQUIRED:"1",
    VIDARR_FOREVER_MARKET:market,VIDARR_HOUSE:env.VIDARR_HOUSE,VIDARR_FACTION:env.VIDARR_FACTION,
    BATTLENET_CLIENT_ID:env.BATTLENET_CLIENT_ID,BATTLENET_CLIENT_SECRET:env.BATTLENET_CLIENT_SECRET});
}
const api=await import("../.artifacts/routes.mjs");
const items=new Map(),details=new Map();
for(const [row,detail] of JSON.parse(gunzipSync(readFileSync(env.VIDARR_CATALOG||"local/catalog.json.gz")))){
  items.set(row.externalId,row);details.set(row.id,detail);
}
// The checked-in Journal tables carry the item-to-boss mapping. Never infer it from names.
const tables=JSON.parse(readFileSync("apps/web/data/wow/gear-farm-rewards.json")).tables;
const drops=new Map(JSON.parse(gunzipSync(readFileSync("local/drops.json.gz"))).map(([row,entity])=>{
  details.set(row.id,entity);
  if(!items.has(row.externalId)) items.set(row.externalId,row);
  return [row.externalId,row];
}));
const instances=tables.JournalInstance.map(i=>({id:"instance-"+i.ID,externalId:i.ID,name:i.Name_lang,type:"instance"}));
function relations(id){
  const [type,key]=id.split("-");
  if(type==="instance")return tables.JournalEncounter.filter(b=>b.JournalInstanceID===+key)
    .map(b=>({entity:{id:"boss-"+b.ID,externalId:b.ID,name:b.Name_lang,type:"encounter"}}));
  if(type!=="boss")return [];
  return tables.JournalEncounterItem.filter(x=>x.JournalEncounterID===+key && x.Flags===0 &&
    x.FactionMask===255 && !x.WorldStateExpressionID && [0,37].includes(x.DisplaySeasonID) && drops.has(x.ItemID))
    .map(x=>({entity:drops.get(x.ItemID),attributes:{source_type:"encounter",source_id:+key,difficulty_mask:x.DifficultyMask}}));
}
const nativeFetch=globalThis.fetch;
globalThis.fetch=async(input,init={})=>{
  const url=new URL(input instanceof Request?input.url:input);
  const headers=new Headers(init.headers);
  if(url.origin===env.ROTATION_WORKER_URL) headers.set("authorization","Bearer "+engineKey);
  if(url.origin==="http://catalog.local"){
    const query=url.searchParams;
    if(url.pathname==="/v1/game/entity-summaries" && query.has("externalIds")){
      const data=query.get("externalIds").split(",").map(id=>items.get(+id)).filter(Boolean);
      return Response.json({data,pagination:{hasMore:false}});
    }
    if(query.get("type")==="instance"){
      return Response.json({data:instances,pagination:{hasMore:false}});
    }
    const parts=url.pathname.split("/");
    if(parts.at(-1)==="relationships"){
      return Response.json({data:relations(parts.at(-2)),pagination:{hasMore:false}});
    }
    const id=decodeURIComponent(parts.at(-1));
    const detail=details.get(id)||instances.find(r=>r.id===id);
    if(detail) return Response.json(detail);
    return new Response(null,{status:url.pathname.includes("/entities/")?404:503});
  }
  if(/^https:\/\/(eu|us|kr|tw)\.api\.blizzard\.com$/.test(url.origin)){
    const equipment=api.equipmentFor(url);
    if(equipment) return Response.json(equipment);
    if(headers.get("authorization")==="Bearer vidarr-local"){
      if(!live) return new Response(null,{status:503});
      headers.set("authorization","Bearer "+await api.auctionApplicationToken());
    }
  }
  return nativeFetch(input,{...init,headers,redirect:"error"});
};
const initial=api.initial?await api.importCharacter(api.initial):null;
const config={initial,simc:!!env.ROTATION_WORKER_URL,forever:!!env.FOREVER_AUCTION_URL,
  live,
  retailLots:api.marketSize,foreverFile:!!env.VIDARR_FOREVER_MARKET,catalog:items.size};
const publicDir=realpathSync("apps/web/public");
const files=new Map([["/","local/index.html"],["/ui.js",".artifacts/ui.js"],["/ui.css",".artifacts/ui.css"]]);
const types={".html":"text/html",".css":"text/css",".js":"text/javascript",".webp":"image/webp",".svg":"image/svg+xml",".png":"image/png",".jpg":"image/jpeg"};
async function dispatch(req,res){
  const host=req.headers.host, port=req.socket.localPort;
  if(!["localhost","127.0.0.1"].some(h=>host===h+":"+port) || req.headers["sec-fetch-site"]==="cross-site" ||
     (req.headers.origin && req.headers.origin!=="http://"+host)) return new Response(null,{status:403});
  const url=new URL(req.url,"http://"+host);
  if(url.host!==host) return new Response(null,{status:403});
  const path=url.pathname;
  if(req.method==="GET" && path==="/local/config")return Response.json(config);
  if(req.method==="GET" && (files.has(path)||/^\/(assets|images|brand|media)\//.test(path))){
    const file=files.get(path)||resolve(publicDir,"."+decodeURIComponent(path));
    if(!types[extname(file)] || !existsSync(file) || (!files.has(path)&&!realpathSync(file).startsWith(publicDir+"/")))return new Response(null,{status:404});
    return new Response(readFileSync(file),{headers:{"Content-Type":types[extname(file)]}});
  }
  if(path==="/local/export" && req.method==="GET"){
    const profile=api.exportCharacter(url.searchParams.get("slug"));
    if(!profile)return new Response(null,{status:404});
    return Response.json(profile,{headers:{"Content-Disposition":'attachment; filename="character.json"'}});
  }
  if(path==="/api/wow/transmog/icon" && req.method==="GET"){
    const id=Number(url.searchParams.get("item"));
    if(config.live && Number.isSafeInteger(id) && id>0){
      const token=await api.auctionApplicationToken();
      const reply=await nativeFetch("https://eu.api.blizzard.com/data/wow/media/item/"+id+"?namespace=static-eu",
        {headers:{Authorization:"Bearer "+token},redirect:"error",signal:AbortSignal.timeout(8000)});
      if(reply.ok){
        const icon=(await reply.json()).assets?.find(a=>a.key==="icon")?.value;
        if(icon?.startsWith("https://render.worldofwarcraft.com/"))return Response.redirect(icon);
      }
    }
    return new Response(readFileSync(publicDir+"/assets/wow/icon-unverified.svg"),{headers:{"content-type":"image/svg+xml"}});
  }
  let body;
  if(["POST","DELETE"].includes(req.method)){
    if(req.headers.origin!=="http://"+host) return new Response(null,{status:403});
    const chunks=[];let size=0;
    for await(const part of req){
      if((size+=part.length)>4*1024*1024)return new Response(null,{status:413});
      chunks.push(part);
    }
    if(size)body=Buffer.concat(chunks);
  }
  if(path==="/local/import" && req.method==="POST"){
    try{return Response.json(await api.importCharacter(JSON.parse(body)))}
    catch(e){return Response.json({error:e.message.slice(0,180)},{status:400})}
  }
  const route=api.routes.get(path);
  if(!route||!["GET","POST","DELETE"].includes(req.method)||!route[req.method])return new Response(null,{status:404});
  const abort=new AbortController();
  res.on("close",()=>{if(!res.writableEnded)abort.abort()});
  const request=new Request(url,{method:req.method,body,headers:{host,origin:url.origin,"content-type":"application/json"},signal:abort.signal});
  return route[req.method](Object.assign(request,{nextUrl:url,cookies:new Map()}));
}
const server=createServer(async(req,res)=>{
  try{
    const reply=await dispatch(req,res);
    res.writeHead(reply.status,{...Object.fromEntries(reply.headers),"cache-control":"private,no-store","x-frame-options":"DENY","referrer-policy":"no-referrer"});
    res.end(Buffer.from(await reply.arrayBuffer()));
  }catch(e){console.error(e.message);res.writeHead(500);res.end('{"error":"local_error"}')}
}).listen(port,"127.0.0.1",()=>console.log("Vidarr • http://127.0.0.1:"+server.address().port));
