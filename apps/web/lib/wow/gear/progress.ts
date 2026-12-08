import "server-only";
import {createHmac} from "node:crypto";
import {farmArchive,archiveLifetime} from "../gearFarm/archive";

export function progressStore(owner:string,edition:unknown,profile:unknown) {
  if (!owner || (edition!=="forever" && edition!=="retail") ||
      typeof profile!=="string" || !profile.length || profile.length>1024)throw new Error("invalid_scope");
  const key=JSON.stringify(["obtained",edition,owner,profile]);
  const archive=farmArchive(key);
  if (!archive || !process.env.AUTH_SECRET)throw new Error("unavailable");
  function read() {
    const saved=archive!.read();
    const done:number[]=saved && saved.until>Date.now()?saved.done:[];
    const version=createHmac("sha256",process.env.AUTH_SECRET!).update(JSON.stringify([key,saved?.revision??0,done])).digest("hex");
    return {done,version};
  }
  return {read,change(id:unknown,obtained:unknown,version:unknown) {
    if(typeof id!=="number"||!Number.isSafeInteger(id)||id<1||id>2147483647||typeof obtained!=="boolean"||
      typeof version!=="string"||!/^[a-f0-9]{64}$/.test(version))throw new Error("invalid_change");
    return archive.exclusive(()=>{
      const latest=read();
      if(version!==latest.version)return {...latest,conflict:true};
      const next=new Set(latest.done);
      if(obtained)next.add(id);else next.delete(id);
      if(next.size>512)throw new Error("invalid_change");
      if(!archive.save({done:[...next],revision:latest.version,until:Date.now()+archiveLifetime}))throw new Error("unavailable");
      return {...read(),conflict:false};
    });
  }};
}
