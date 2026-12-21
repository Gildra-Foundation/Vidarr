import {execFile} from "node:child_process";
import {mkdtempSync, rmSync} from "node:fs";
import {createServer} from "node:net";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {promisify} from "node:util";
import {once} from "node:events";

// Only an expiring application grant crosses the container boundary.
const request = `
import base64, json, os
from live_market import fetch
key = os.environ["BATTLENET_CLIENT_ID"] + ":" + os.environ["BATTLENET_CLIENT_SECRET"]
result,_ = fetch("https://oauth.battle.net/token",
    {"Authorization":"Basic "+base64.b64encode(key.encode()).decode()},
    b"grant_type=client_credentials")
print(json.dumps([result["access_token"],result["expires_in"]]))
`;

async function issue(){
  const start = Date.now();
  try {
    const {stdout} = await promisify(execFile)("docker", [
      "exec","-w","/release","wowarcana-dev-forever-market-1","python3","-B","-c",request
    ], {timeout:30000,maxBuffer:16384});
    const [access_token,ttl] = JSON.parse(stdout);
    const expires_at = Math.floor(start/1000) + Number(ttl) - 90;
    if(typeof access_token==="string" && access_token && expires_at>Date.now()/1000)
      return {access_token,expires_at};
  } catch {
    // Never propagate child output or the OAuth response.
  }
  throw Error("Не удалось получить токен Blizzard через dev-контейнер Gildra");
}

export async function connectDev(){
  let cached, pending;
  async function grant(){
    if(cached?.expires_at>Date.now()/1000) return cached;
    pending ??= issue().then(value=>cached=value).finally(()=>{pending=undefined});
    return pending;
  }
  await grant();
  // Private directory (0700). No HTTP endpoint, token file or child environment secret.
  const dir=mkdtempSync(join(tmpdir(),"vidarr-"));
  const path=join(dir,"oauth.sock");
  process.on("exit",()=>rmSync(dir,{recursive:true,force:true}));
  const server=createServer(socket=>{
    socket.on("error",()=>socket.destroy());
    grant().then(value=>socket.end(JSON.stringify(value)),()=>socket.end("{}"));
  });
  server.listen(path);
  await once(server,"listening");
  globalThis.__vidarrToken=async()=>(await grant()).access_token;
  return path;
}
