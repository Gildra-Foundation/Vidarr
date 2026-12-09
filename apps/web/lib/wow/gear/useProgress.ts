"use client";
import {useEffect,useMemo,useRef,useState} from "react";
import type {Visit} from "./routes";
import type {Edition} from "./slots";

type Progress={version:string;done:number[];visits:Visit[]};
type Update=number|Visit|"undo";
type Scope={edition:Edition;profile:string};
type Display={scope:Scope;done:number[];visits:Visit[];failed:boolean;busy:boolean};

export function useProgress(edition:Edition,profile:string) {
  // A return to the same profile after logout must still wait for a fresh read.
  const scope=useMemo(()=>({edition,profile}),[edition,profile]);
  const [state,set]=useState<Display>();
  const change=useRef<(id:Update)=>void>(()=>{});
  useEffect(()=>{
    if(!scope.profile)return;
    const controller=new AbortController();
    let latest:Progress|undefined;
    let pending:{abort:AbortController;writing:boolean}|undefined;
    async function sync(id?:Update) {
      const writing=id!==undefined;
      if(controller.signal.aborted||pending?.writing||(!writing&&pending)||(writing&&!latest))return;
      // Give a user edit priority over a timer/focus read. Send the last
      // confirmed version so a concurrent device change still returns 409.
      pending?.abort.abort();
      const request={abort:new AbortController(),writing};
      pending=request;
      const signal=AbortSignal.any([controller.signal,request.abort.signal]);
      const update=id===undefined||!latest?{}:typeof id==="number"?
        {id,obtained:!latest.done.includes(id),version:latest.version}:{visit:id,version:latest.version};
      if(writing&&latest)set({scope,visits:latest.visits,done:typeof id!=="number"?latest.done:
        latest.done.includes(id)?latest.done.filter(n=>n!==id):[...latest.done,id],busy:true,failed:false});
      try {
        const response=await fetch("/api/wow/gear-progress",{method:"POST",cache:"no-store",
          headers:{"Content-Type":"application/json"},body:JSON.stringify({...scope,...update}),
          signal:AbortSignal.any([signal,AbortSignal.timeout(10000)])});
        if(signal.aborted)return;
        if(response.status===401)latest=undefined;
        if(!response.ok&&response.status!==409)throw new Error();
        const result=await response.json();
        if(signal.aborted)return;
        if(!Array.isArray(result.done)||!Array.isArray(result.visits)||!result.version)throw new Error();
        latest=result;
        set({scope,visits:result.visits,done:result.done,failed:response.status===409,busy:false});
      } catch {
        if(!signal.aborted)set({scope,visits:latest?.visits??[],done:latest?.done??[],failed:true,busy:!latest});
      } finally {if(pending===request)pending=undefined;}
    }
    const refresh=()=>{if(!document.hidden)void sync();};
    change.current=id=>void sync(id);
    void sync();
    const timer=setInterval(refresh,15000);
    window.addEventListener("focus",refresh);
    return ()=>{controller.abort();clearInterval(timer);window.removeEventListener("focus",refresh);};
  },[scope]);
  const current=state?.scope===scope?state:undefined;
  return {visits:current?.visits??[],record:(v:Visit|"undo")=>change.current(v),done:current?.done??[],
    failed:current?.failed,busy:current?.busy??true,toggle:(id:number)=>change.current(id)};
}
