"use client";
import {useState} from "react";
import {useProgress} from "@/lib/wow/gear/useProgress";

export default function ProgressFixture(){
  const [edition,setEdition]=useState<"retail"|"forever">("retail");
  const [profile,setProfile]=useState("a");
  const progress=useProgress(edition,profile);
  return <>
    <button onClick={()=>setEdition(edition==="retail"?"forever":"retail")}>Edition</button>
    <button onClick={()=>setProfile(profile==="a"?"b":"a")}>Character</button>
    <button disabled={progress.busy} onClick={()=>progress.toggle(130)}>Obtained</button>
    <button disabled={progress.busy} onClick={()=>progress.record({id:"test",tracked:[130],drops:[],seconds:300})}>Visit</button>
    <output>{[edition,profile,progress.done.join(","),progress.visits.length,progress.failed?"failed":"ok"].join("/")}</output>
  </>;
}
