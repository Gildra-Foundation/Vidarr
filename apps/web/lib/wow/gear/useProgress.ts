"use client";
import {useEffect,useRef,useState} from "react";
import type {Visit} from "./routes";
import type {Edition} from "./slots";

type Progress={version:string;done:number[];visits:Visit[]};
type Update=number|Visit|"undo";
export function useProgress(edition:Edition,profile:string) {
  const [state,set]=useState<{profile:string;done:number[];visits?:Visit[];failed?:boolean;busy?:boolean}>({profile:"",done:[]});
  const change=useRef<(id:Update)=>void>(()=>{});
  useEffect(()=>{
    if(!profile)return;
    const controller=new AbortController();
    let latest:Progress|undefined,busy=false;
    const signal=controller.signal;
    async function sync(id?:Update) {
      if(busy||signal.aborted)return;
      busy=true;
      const update=id===undefined||!latest?{}:typeof id==="number"?
        {id,obtained:!latest.done.includes(id),version:latest.version}:{visit:id,version:latest.version};
      if(id!==undefined&&latest)set({profile,visits:latest.visits,done:typeof id!=="number"?latest.done:
        latest.done.includes(id)?latest.done.filter(n=>n!==id):[...latest.done,id],busy:true});
      try {
        const response=await fetch("/api/wow/gear-progress",{method:"POST",cache:"no-store",
          headers:{"Content-Type":"application/json"},body:JSON.stringify({edition,profile,...update}),
          signal:AbortSignal.any([signal,AbortSignal.timeout(10000)])});
        if(response.status===401)latest=undefined;
        if(!response.ok&&response.status!==409)throw new Error();
        const result=await response.json();
        if(!Array.isArray(result.done)||!result.version)throw new Error();
        latest=result;
        if(!signal.aborted)set({profile,visits:result.visits,done:result.done,failed:response.status===409});
      } catch {
        if(!signal.aborted)set({profile,visits:latest?.visits,done:latest?.done??[],failed:true});
      } finally {busy=false;}
    }
    const refresh=()=>{if(!document.hidden)void sync();};
    change.current=id=>void sync(id);
    void sync();
    const timer=setInterval(refresh,15000);
    window.addEventListener("focus",refresh);
    return ()=>{controller.abort();clearInterval(timer);window.removeEventListener("focus",refresh);};
  },[edition,profile]);
  return {visits:state.profile===profile?state.visits??[]:[],record:(v:Visit|"undo")=>change.current(v),done:state.profile===profile?state.done:[],failed:state.profile===profile&&state.failed,
    busy:state.profile!==profile||state.busy,toggle:(id:number)=>change.current(id)};
}
