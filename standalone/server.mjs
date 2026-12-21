import {createServer} from "node:http";
import {readFileSync} from "node:fs";
import {pick,presets,available} from "./picker.mjs";

const page = readFileSync(new URL("index.html",import.meta.url));
const port = Number(process.env.PORT || 4173);
let busy = false;
createServer(async (req,res)=>{
  function send(status,data){
    res.writeHead(status,{"Content-Type":"application/json","Cache-Control":"no-store"});
    res.end(JSON.stringify(data));
  }
  if(!["localhost","127.0.0.1"].some(h=>req.headers.host===h+":"+port)) return send(403,{});
  if(req.method==="GET" && req.url==="/"){
    res.writeHead(200,{"Content-Type":"text/html; charset=utf-8","X-Frame-Options":"DENY"});
    return res.end(page);
  }
  if(req.method==="GET" && req.url==="/config") return send(200,{presets,available});
  if(req.method!=="POST" || req.url!=="/pick") return send(404,{});
  if(req.headers["content-type"]!=="application/json" ||
     (req.headers.origin && req.headers.origin!=="http://"+req.headers.host)) return send(403,{});
  if(busy) return send(409,{error:"Уже идёт расчёт."});
  busy=true;
  try {
    let body="";
    req.setEncoding("utf8");
    for await(const chunk of req){
      body+=chunk;
      if(body.length>16384) return send(413,{error:"Слишком большой список."});
    }
    send(200,await pick(JSON.parse(body)));
  } catch(e) {
    console.error(e.message.slice(0,500));
    send(400,{error:e.code || e.stderr ? "Ошибка симулятора или Python. Проверьте терминал." : e.message.slice(0,180)});
  } finally { busy=false; }
}).listen(port,"127.0.0.1",()=>console.log("Vidarr • http://127.0.0.1:"+port));
