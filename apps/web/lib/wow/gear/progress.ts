import "server-only";
import {createHmac} from "node:crypto";
import {farmArchive,archiveLifetime} from "../gearFarm/archive";
import {isForeverRollId} from "./foreverProgress";
import type {Visit} from "./routes";

type ItemCheck=(id:unknown)=>id is number;
function visit(raw:unknown,item:ItemCheck):Visit {
  if(!raw||typeof raw!=="object")throw new Error("invalid_visit");
  const {id,seconds,drops,tracked}=raw as Visit;
  if(typeof id!=="string"||!/^[a-z0-9:-]{1,140}$/.test(id)||!Number.isSafeInteger(seconds)||seconds<=0||seconds>86400||
     !Array.isArray(tracked)||tracked.length<1||tracked.length>128||!tracked.every(item)||new Set(tracked).size!==tracked.length||
     !Array.isArray(drops)||drops.some(n=>!tracked.includes(n))||new Set(drops).size!==drops.length)throw new Error("invalid_visit");
  return {id,seconds,drops,tracked};
}

export function progressStore(owner:string,edition:unknown,profile:unknown) {
  if (!owner || (edition!=="forever" && edition!=="retail") ||
      typeof profile!=="string" || !profile.length || profile.length>1024)throw new Error("invalid_scope");
  const item:ItemCheck=(id):id is number=>typeof id==="number"&&Number.isSafeInteger(id)&&id>0&&
    (id<=2147483647||edition==="forever"&&isForeverRollId(id));
  const key=JSON.stringify(["obtained",edition,owner,profile]);
  const archive=farmArchive(key);
  if (!archive || !process.env.AUTH_SECRET)throw new Error("unavailable");
  function read() {
    const saved=archive!.read();
    const available=saved&&saved.until>Date.now();
    const done:number[]=available?saved.done:[];
    const visits:Visit[]=available?saved.visits??[]:[];
    const version=createHmac("sha256",process.env.AUTH_SECRET!).update(JSON.stringify([key,saved?.revision??0,done,visits])).digest("hex");
    return {done,visits,version};
  }
  function change(id:unknown,obtained:unknown,version:unknown,run?:unknown) {
    if(typeof version!=="string"||!/^[a-f0-9]{64}$/.test(version))throw new Error("invalid_change");
    if(run===undefined&&(!item(id)||typeof obtained!=="boolean"))throw new Error("invalid_change");
    return archive!.exclusive(()=>{
      const latest=read();
      if(version!==latest.version)return {...latest,conflict:true};
      const next=new Set(latest.done),visits=[...latest.visits];
      if(run!==undefined){
        if(id!==undefined||obtained!==undefined)throw new Error("invalid_change");
        if(run==="undo")visits.pop();
        else visits.push(visit(run,item));
      }else{
        if(!item(id)||typeof obtained!=="boolean")throw new Error("invalid_change");
        if(obtained)next.add(id);else next.delete(id);
      }
      if(next.size>512||visits.length>512)throw new Error("invalid_change");
      if(!archive!.save({done:[...next],visits,revision:latest.version,until:Date.now()+archiveLifetime}))throw new Error("unavailable");
      return {...read(),conflict:false};
    });
  }
  return {read,change};
}
