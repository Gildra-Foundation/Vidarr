"use client";
import dynamic from "next/dynamic";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import type { CharacterAppearanceProfile } from "@/lib/wow/characterAudit";
import { AtlasButton } from "@gildra/atlas-ui/AtlasButton";
import { AtlasSelect } from "@gildra/atlas-ui/AtlasField";
import { foreverRacePortrait } from "@/lib/games/wow/assets";
import { currentOwner } from "@/lib/arcana/store";
import { chrModelIdForRace } from "@/lib/wow/chrModels";
import { inventoryCopy } from "./inventoryCopy";
import s from "./equipment.module.css";

const Model = dynamic(()=>import("@/components/wow/audit/CharacterModelViewer").then(m=>m.CharacterModelViewer),{ssr:false});
type Appearance = Pick<CharacterAppearanceProfile,"modelId"|"modelItems"|"customizations"|"presetId">;
type Props = {render?:string;ru:boolean; name:string; id:string; classic?:boolean; pending?:boolean; appearance?:Appearance; slots:ReactNode[]; extra?:ReactNode[]; ranged?:{active:boolean;toggle:()=>void}; partial?:boolean};

// WoWSims Race enum order differs from Blizzard's ChrRaces table.
const races = ["Dwarf","Gnome","Human","NightElf","Orc","Tauren","Troll","Undead"];
const raceIds = [3,7,1,4,2,6,8,5];
export function importedModel(race:unknown,gender:unknown) {
  const index = typeof race==="number" ? race-1 : races.indexOf(String(race).replace(/^Race/,""));
  const female = gender==="Female" || gender==="FEMALE" || gender==="GenderFemale" || gender===1;
  return chrModelIdForRace(raceIds[index]??1,female)??1;
}

export function Inventory({ru,name,id,classic,appearance,slots,extra,ranged,partial,render,pending}:Props) {
  const copy=inventoryCopy[ru?"ru":"en"];
  const stage=useRef<HTMLDivElement>(null);
  const [visible,show]=useState(false);
  const [preview,choose]=useState<number>();
  const modelId=preview??appearance?.modelId;
  useEffect(()=>{
    const node=stage.current;
    if (!node) return;
    const observer=new IntersectionObserver(entries=>{
      if (entries.some(e=>e.isIntersecting)) { show(true); observer.disconnect(); }
    },{rootMargin:"680px"});
    observer.observe(node);
    return ()=>observer.disconnect();
  },[]);
  return <div className={s.inventory}>
    <div className={s.column}>{slots.slice(0,6)}{extra}</div>
    <div className={s.stage} ref={stage}>
      {appearance && modelId ? <Stage key={JSON.stringify([id,modelId,appearance.modelItems,appearance.customizations])}
        name={name} id={id} ru={ru} visible={visible && !pending} render={render} classic={classic} appearance={{...appearance,modelId}}/> :
        <div className={s.waiting} aria-hidden/>}
      <div className={s.caption}>
        <strong>{name}</strong>
        {partial && <small>{copy.partial}</small>}
      </div>
    </div>
    <div className={s.column}>{slots.slice(6,14)}</div>
    <div className={s.weapons}>{slots.slice(14)}</div>
    {classic && <div className={s.preview}>
      <label htmlFor="arcana-body">{copy.body}</label>
      <AtlasSelect id="arcana-body" value={modelId??1} onChange={event=>choose(Number(event.target.value))}>
        {raceIds.flatMap((race,i)=>[false,true].map(female=>{
          const value=chrModelIdForRace(race,female);
          return <option key={value} value={value}>{copy.races[i]} · {female?copy.female:copy.male}</option>;
        }))}
      </AtlasSelect>
      {ranged && <AtlasButton size="sm" aria-pressed={ranged.active} onClick={ranged.toggle}>{copy.ranged}</AtlasButton>}
      <small>{copy.hint}</small>
    </div>}
  </div>;
}

type StageProps=Pick<Props,"id"|"name"|"ru"|"classic"|"render"> & {appearance:Appearance;visible:boolean};

function Stage({classic,render,appearance,id,name,ru,visible}:StageProps) {
  const copy=inventoryCopy[ru?"ru":"en"];
  const key="arcana-view-"+(classic?"forever":"retail");
  const identity=JSON.stringify([currentOwner(),id,appearance.modelId,appearance.modelItems,appearance.customizations]);
  const [flat,mode]=useState(()=>{
    try {return localStorage.getItem(key)==="2D";} catch {return false;}
  });
  const [portrait,setPortrait]=useState<string|undefined>(()=>{
    if (render) return render;
    try {
      const stored=JSON.parse(sessionStorage.getItem(key+"-still")??"null");
      if (stored?.identity===identity && stored.src?.startsWith("data:image/")) return stored.src;
    } catch { /* Private browsing can disable storage. */ }
  });
  const [status,setStatus]=useState("loading");
  const [failed,fail]=useState(false);
  const saveStill=useCallback((src:string|null)=>{
    if (!src && classic) return;
    if (!src) {fail(true);mode(false);return;}
    setPortrait(src);
    try {sessionStorage.setItem(key+"-still",JSON.stringify({identity,src}));} catch { /* Keep it in memory. */ }
  },[classic,key,identity]);
  function select(next:boolean) {
    if (next===flat) return;
    if (!next && (classic || portrait)) setStatus("loading");
    mode(next);
    fail(false);
    try {localStorage.setItem(key,next?"2D":"3D");} catch { /* Memory only. */ }
  }
  // An import has no Battle.net render. A 2D visit must never mount WebGL.
  const staticView=flat && (classic || !!portrait);
  const model=appearance.modelId;
  const race=raceIds.indexOf(Math.ceil(model/2));
  const capture=classic ? !portrait : flat;
  const badge=classic && flat && !portrait;
  return <>
    <div className={s.switcher} role="group" aria-label={copy.view} data-flat={flat}>
      <button type="button" aria-pressed={flat} onClick={()=>select(true)}>2D</button>
      <button type="button" aria-pressed={!flat} onClick={()=>select(false)}>3D</button>
    </div>
    {visible && !staticView && <Model classic={classic} lang={ru?"ru":"en"} appearance={appearance}
      onStatus={setStatus} onStill={capture?saveStill:undefined} characterName={name} characterSlug={id}/>}
    {badge ? <div className={s.badge}>
      {/* eslint-disable-next-line @next/next/no-img-element -- bundled small race portrait */}
      <img src={foreverRacePortrait(model)} alt={name} width={96} height={96}/>
      <span>{copy.races[race]}</span>
    </div> : portrait && (flat || status==="loading") ? <div className={s.still} data-official={portrait===render}>
      {/* eslint-disable-next-line @next/next/no-img-element -- Battle.net render or a local transparent frame */}
      <img src={portrait} alt={name} loading="lazy" decoding="async" onError={()=>setPortrait(undefined)}/>
    </div> : status==="loading" && <div className={s.waiting} aria-hidden/>}
    {failed && <small className={s.failed} role="alert">{copy.failed}</small>}
  </>;
}
