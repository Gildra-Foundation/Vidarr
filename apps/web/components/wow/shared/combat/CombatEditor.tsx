"use client";
import {useEffect,useEffectEvent,useId,useRef,useState} from "react";
import {AtlasButton} from "@gildra/atlas-ui/AtlasButton";
import {AtlasCheckbox,AtlasInput,AtlasSelect} from "@gildra/atlas-ui/AtlasField";
import {AtlasTooltip} from "@gildra/atlas-ui/AtlasTooltip";
import {ArrowDown,ArrowUp,Check,GripVertical,Plus,X} from "lucide-react";
import {ResilientImage} from "@/components/media/ResilientImage";
import {supportsRaidTiming,availableAuras,conflictingConditions,incompatibleTalents,missingGenerator,policyBuffs,policySpec,type CombatCondition,type CombatLibrary,type CombatPolicy,
  type CombatProfile,type CombatRule,type CombatSetup,type Edition} from "@/lib/wow/gear/combatPolicy";
import {conditionSummary,abilities,hint,label,editorCopy} from "./combatCopy";
import styles from "./combat.module.css";

type Props=CombatSetup & {
  spec?:string;
  edition:Edition; character:string; ru:boolean; signedIn:boolean; locked?:boolean;
  unavailable?:readonly string[]; talents?:string; onChange:(next:CombatSetup)=>void;
};
function move<T>(rows:T[],from:number,to:number) {
  const next=rows.slice();
  if(from>=0 && from<rows.length && to>=0 && to<rows.length) next.splice(to,0,...next.splice(from,1));
  return next;
}
export function DurationPresets({ru,value,set}:{ru:boolean;value?:number;set:(value:number)=>void}) {
  return <div className={styles.bar}>{[30,60,120,180,300,600].map(n=>
    <AtlasButton key={n} size="sm" aria-pressed={value===n} variant={value===n?"secondary":"ghost"}
      onClick={()=>set(n)}>{n===30?editorCopy[ru?"ru":"en"].short:(n/60)+editorCopy[ru?"ru":"en"].minutes}</AtlasButton>)}</div>;
}

function Profiles({open,edition,spec=policySpec[edition],talents,unavailable,character,ru,combatPolicy,encounter,onChange}:Props & {open:boolean}) {
  const [book,setBook]=useState<CombatLibrary>();
  const [id,select]=useState(""),[name,rename]=useState("");
  const [message,notify]=useState(""),[pending,wait]=useState(false);
  const t=(en:string,ruText:string)=>ru?ruText:en;
  const [attempt,retry]=useState(0);
  const listing=useRef<AbortController|null>(null);
  const conflictText=t("Profiles changed in another tab. Select one again or save this draft under a new name.",
    "Профили изменены в другой вкладке. Выберите профиль заново или сохраните черновик под новым именем.");
  const refresh=useEffectEvent((data:CombatLibrary)=>{
    if(id&&book?.revision!==data.revision){
      select("");
      notify(conflictText);
    }
    setBook(data);
  });
  const writing=useEffectEvent(()=>pending);
  useEffect(()=>{
    if(!open||writing())return;
    const controller=new AbortController();
    listing.current=controller;
    fetch("/api/wow/gear-profiles",{method:"POST",headers:{"Content-Type":"application/json"},
      signal:controller.signal,body:JSON.stringify({edition,character,spec,action:"list"})})
      .then(async r=>{if(!r.ok)throw Error();const data=await r.json();if(!controller.signal.aborted)refresh(data);})
      .catch(()=>{if(!controller.signal.aborted)notify(editorCopy[ru?"ru":"en"].loadError);});
    return ()=>controller.abort();
  },[edition,spec,character,ru,attempt,open]);
  const invalid=!!missingGenerator(combatPolicy)||combatPolicy?.rules.length===0||incompatibleTalents(combatPolicy,talents,unavailable);
  function choose(p?:CombatProfile) {
    select(p?.id??"");rename(p?.name??"");notify("");
    if(p)onChange({combatPolicy:p.combatPolicy,encounter:p.encounter});
  }
  async function save(action:"save"|"delete",copy=false) {
    if(!book || pending || (action==="save"&&invalid))return;
    const newName=copy?name.slice(0,37)+t(" (copy)"," (копия)"):name.trim();
    if(action==="delete"&&!window.confirm(t("Delete this profile?","Удалить профиль?")))return;
    listing.current?.abort();
    wait(true);notify("");
    try {
      const r=await fetch("/api/wow/gear-profiles",{method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({edition,character,spec,revision:book.revision,action,
          id:copy?undefined:id||undefined,name:newName,encounter,combatPolicy})});
      if(r.status===409){
        setBook(await r.json());select("");notify(conflictText);return;
      }
      if(!r.ok)throw Error();
      const updated:CombatLibrary=await r.json();
      setBook(updated);
      if(action==="delete")choose();
      else {
        const saved=updated.profiles.find(p=>p.name===newName);
        select(saved!.id);rename(saved!.name);notify(t("Saved","Сохранено"));
      }
    } catch {notify(t("Check the profile name and settings, then retry.","Проверьте название и настройки профиля и повторите попытку."));}
    finally {wait(false);}
  }
  if(!book)return <div role="status">{message||t("Loading…","Загрузка…")}{message&&
    <AtlasButton onClick={()=>{notify("");retry(n=>n+1);}}>{t("Retry","Повторить")}</AtlasButton>}</div>;
  return <fieldset className={styles.bar} disabled={pending}>
    <AtlasSelect aria-label={t("Profile","Профиль")} value={id} onChange={e=>choose(book.profiles.find(p=>p.id===e.target.value))}>
      <option value="">{t("New profile","Новый профиль")}</option>
      {book.profiles.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}
    </AtlasSelect>
    <AtlasInput aria-label={t("Profile name","Название профиля")} placeholder={t("Profile name","Название профиля")}
      value={name} onChange={e=>rename(e.target.value)} maxLength={48} onKeyDown={e=>{if(e.key==="Enter"){e.preventDefault();if(name.trim())void save("save");}}}/>
    <AtlasButton size="sm" disabled={!name.trim()||invalid} onClick={()=>void save("save")}>{t("Save","Сохранить")}</AtlasButton>
    {id&&<><AtlasButton size="sm" disabled={!name.trim()||invalid} onClick={()=>void save("save",true)}>{t("Duplicate","Дублировать")}</AtlasButton>
      <AtlasButton size="sm" variant="ghost" onClick={()=>void save("delete")}>{t("Delete","Удалить")}</AtlasButton></>}
    <span role="status">{message}</span>
  </fieldset>;
}

function Conditions({value,ru,edition,spec,talents,set}:{talents?:string;spec:string;value:CombatCondition[];ru:boolean;edition:Edition;set:(v:CombatCondition[])=>void}) {
  const t=(en:string,r:string)=>ru?r:en;
  const auras=availableAuras(edition,talents);
  const kinds=spec!==policySpec[edition]?["targets","seconds","remaining",edition==="forever"?"phase":"health"]:["rage","targets","seconds","remaining",...(auras.length?["buff"]:[]),...(auras.includes("flurry")?["stacks"]:[]),edition==="forever"?"phase":"health"];
  const unavailable=t(" (talent unavailable)"," (нет таланта)");
  function initial(kind:CombatCondition["kind"]):CombatCondition{
    if(kind==="buff")return {kind,aura:auras[0],active:true};
    if(kind==="phase")return {kind,value:"execute"};
    return {kind,op:kind==="remaining"||kind==="health"?"lte":"gte",value:kind==="targets"?2:kind==="stacks"?1:30};
  }
  return <div className={styles.stack}>
    {value.map((c,i)=>{
      const change=(next:CombatCondition)=>set(value.map((item,k)=>k===i?next:item));
      return <div className={styles.bar} key={i}>
        <AtlasSelect aria-label={t("Condition","Условие")} value={c.kind} onChange={e=>change(initial(e.target.value as CombatCondition["kind"]))}>
          {!kinds.includes(c.kind)&&<option disabled value={c.kind}>{label(c.kind,ru)+unavailable}</option>}
          {kinds.map(k=><option key={k} value={k}>{label(k,ru)}</option>)}
        </AtlasSelect>
        {c.kind==="phase"?<AtlasSelect aria-label={label("phase",ru)} value={c.value} onChange={e=>change({...c,value:e.target.value==="execute"?"execute":"normal"})}>
          <option value="normal">{t("Before Execute","До казни")}</option><option value="execute">{t("Execute","Казнь")}</option></AtlasSelect>
        :c.kind==="buff"?<>
          <AtlasSelect aria-label={label("buff",ru)} value={c.aura} onChange={e=>change({...c,aura:e.target.value})}>
            {!auras.includes(c.aura)&&<option disabled value={c.aura}>{label(c.aura,ru)+unavailable}</option>}
            {auras.map(k=><option key={k} value={k}>{label(k,ru)}</option>)}</AtlasSelect>
          <AtlasSelect aria-label={t("State","Состояние")} value={String(c.active)} onChange={e=>change({...c,active:e.target.value==="true"})}>
            <option value="true">{t("Active","Есть")}</option><option value="false">{t("Absent","Нет")}</option></AtlasSelect></>
        :<>
          <AtlasSelect aria-label={t("Comparison","Сравнение")} value={c.op} onChange={e=>change({...c,op:e.target.value==="lte"?"lte":"gte"})}>
            <option value="gte">≥</option><option value="lte">≤</option></AtlasSelect>
          <AtlasInput aria-label={label(c.kind,ru)} type="number" step={1} required min={c.kind==="targets"?1:0}
            max={{targets:8,stacks:3,seconds:600,remaining:600,health:100,rage:100}[c.kind]}
            value={c.value} onChange={e=>{if(e.target.validity.valid)change({...c,value:e.target.valueAsNumber});}}/></>}
        <AtlasButton size="sm" aria-label={t("Move condition up","Условие выше")} disabled={!i} onClick={()=>set(move(value,i,i-1))}><ArrowUp/></AtlasButton>
        <AtlasButton size="sm" aria-label={t("Move condition down","Условие ниже")} disabled={i===value.length-1} onClick={()=>set(move(value,i,i+1))}><ArrowDown/></AtlasButton>
        <AtlasButton size="sm" aria-label={t("Remove condition","Удалить условие")} onClick={()=>set(value.filter((_,k)=>i!==k))}><X/></AtlasButton>
      </div>;
    })}
    <div className={styles.bar}>
      <AtlasButton size="sm" disabled={value.length>=8} onClick={()=>set([...value,initial(spec===policySpec[edition]?"rage":"targets")])}>{t("Add condition","Добавить условие")}</AtlasButton>
      {!!value.length&&<AtlasButton size="sm" variant="ghost" onClick={()=>set([])}>{t("Clear conditions","Сбросить условия")}</AtlasButton>}
    </div>
  </div>;
}

export function CombatEditor(props:Props) {
  const {edition,spec=policySpec[edition],ru,signedIn,combatPolicy:p,encounter,talents,onChange}=props;
  const t=(en:string,r:string)=>ru?r:en;
  const uid=useId();
  const [open,expand]=useState<boolean>();
  const [drag,dragging]=useState<string>();
  const grip=useRef<{pointer:number;ability:string;list:HTMLOListElement;x:number;y:number;moved:boolean}|null>(null);
  const [announcement,announce]=useState("");
  const catalog=abilities(edition,spec);
  const buttons=catalog.filter(a=>!props.unavailable?.includes(a.key)&&
    (!a.talent||!talents||talents.split("-")[a.talent.tree]?.[a.talent.index]==="1"));
  const conflict=incompatibleTalents(p,talents,props.unavailable);
  const requiredKey=missingGenerator(p);
  const generator=requiredKey&&buttons.find(b=>b.key===requiredKey);
  const mode=p?.mode??"default";
  const set=(combatPolicy?:CombatPolicy)=>onChange({encounter,combatPolicy});
  const update=(patch:Partial<CombatPolicy>)=>{if(p)set({...p,...patch});};
  function switchMode(next:string){
    if(next==="default"){set();return;}
    if (!buttons.length) return;
    const mode=next==="priority"?"priority":"set";
    set(p?{...p,mode}:{version:1,edition,spec,mode,trinkets:true,consumables:true,
      buffs:edition==="retail"?["raid"]:[],rules:buttons.map(b=>({ability:b.key,conditions:[]}))});
  }
  function toggle(ability:string){
    if(!p)return;
    const rules=p.rules.some(r=>r.ability===ability)?p.rules.filter(r=>r.ability!==ability):[...p.rules,{ability,conditions:[]}];
    update({rules});
  }
  function reorder(ability:string,to:number) {
    if(!p||mode!=="priority"||props.locked||to<0||to>=p.rules.length)return;
    const from=p.rules.findIndex(rule=>rule.ability===ability);
    if(from<0||to===from)return;
    update({rules:move(p.rules,from,to)});
    const name=catalog.find(b=>b.key===ability)?.name[ru?"ru":"en"]??ability;
    announce(name+" · "+t("Priority ","Приоритет ")+(to+1)+t(" of "," из ")+p.rules.length);
  }
  function moveAtPointer(){
    const current=grip.current;
    if(!current||!p)return;
    const target=document.elementFromPoint(current.x,current.y)?.closest<HTMLElement>("[data-ability]");
    if(target?.parentElement!==current.list)return;
    reorder(current.ability,p.rules.findIndex(r=>r.ability===target.dataset.ability));
  }
  const scrollAtEdge=useEffectEvent(()=>{
    const current=grip.current;
    if(!current)return false;
    if(!current.list.isConnected||props.locked||mode!=="priority"||!open){
      grip.current=null;
      dragging(undefined);
      return false;
    }
    if(!current.moved)return true;
    const rect=current.list.getBoundingClientRect();
    const dy=current.y<48&&rect.top<0?-8:current.y>innerHeight-48&&rect.bottom>innerHeight?8:0;
    if(dy){
      window.scrollBy({top:dy,behavior:"instant"});
      moveAtPointer();
    }
    return true;
  });
  useEffect(()=>{
    if(!drag)return;
    let frame=requestAnimationFrame(tick);
    function tick(){
      if(scrollAtEdge())frame=requestAnimationFrame(tick);
    }
    return ()=>cancelAnimationFrame(frame);
  },[drag]);
  function row(r:CombatRule,index:number) {
    const button=buttons.find(b=>b.key===r.ability);
    const original=catalog.find(b=>b.key===r.ability);
    const name=(original?.name[ru?"ru":"en"]??r.ability)+(button?"":t(" (talent unavailable)"," (нет таланта)"));
    return <li key={r.ability} data-ability={r.ability} data-dragging={drag===r.ability}>
      <div className={styles.top}>
        {mode==="priority"&&<button type="button" className={styles.handle} aria-label={t("Drag","Переместить")+" "+name}
          aria-keyshortcuts="ArrowUp ArrowDown"
          onKeyDown={e=>{
            if(e.key!=="ArrowUp"&&e.key!=="ArrowDown")return;
            e.preventDefault();
            const handle=e.currentTarget;
            reorder(r.ability,index+(e.key==="ArrowUp"?-1:1));
            requestAnimationFrame(()=>handle.focus());
          }}
          onPointerDown={e=>{
            if(e.button!==0||!e.isPrimary||grip.current)return;
            // Keep capture on the stable list while React moves the keyed row.
            const list=e.currentTarget.closest("ol");
            if(!list)return;
            list.setPointerCapture(e.pointerId);
            grip.current={pointer:e.pointerId,ability:r.ability,list,x:e.clientX,y:e.clientY,moved:false};
            dragging(r.ability);
          }}><GripVertical/>{index+1}</button>}
        <AtlasTooltip content={button?hint(r.ability,ru,spec):name} focusable><span className={styles.spell}>
          {button&&<ResilientImage width={32} height={32} src={button.icon} alt="" draggable={false}/>}{name}</span></AtlasTooltip>
        {p&&mode==="priority"&&<>
          <AtlasButton size="sm" aria-label={name+t(" up"," выше")} disabled={!index} onClick={()=>reorder(r.ability,index-1)}><ArrowUp/></AtlasButton>
          <AtlasButton size="sm" aria-label={name+t(" down"," ниже")} disabled={index===p.rules.length-1} onClick={()=>reorder(r.ability,index+1)}><ArrowDown/></AtlasButton></>}
        <AtlasButton size="sm" variant="ghost" disabled={p?.rules.length===1} aria-label={t("Remove ","Убрать ")+name} onClick={()=>toggle(r.ability)}><X/></AtlasButton>
      </div>
      {conflictingConditions(r.conditions)&&<small role="alert" data-rule-conflict>
        {t("These conditions cannot all be met. This ability will never be used by this rule.",
          "Эти условия не могут выполниться одновременно. По этому правилу способность не применится.")}
      </small>}
      <details className={styles.conditions}><summary>{r.conditions.length?conditionSummary(r.conditions,ru):t("When ready","По готовности")}</summary>
        <Conditions talents={talents} spec={spec} value={r.conditions} ru={ru} edition={edition} set={conditions=>update({rules:p?.rules.map(x=>x===r?{...x,conditions}:x)})}/>
      </details>
    </li>;
  }
  return <details className={styles.editor} onToggle={e=>{if(e.target===e.currentTarget)expand(e.currentTarget.open);}}>
    <summary>{t("Rotation","Ротация")} · {p?mode==="set"?t("My abilities","Мои способности"):t("My priorities","Мои приоритеты"):t("Default","Стандартная")}{conflict&&t(" · Check talents"," · Проверьте таланты")}{generator&&t(" · Missing resource"," · Нужен ресурс")}</summary>
    {open!==undefined&&<fieldset className={styles.stack} disabled={!open||props.locked}>
      {signedIn&&<Profiles key={JSON.stringify([edition,props.character,spec])} open={open} {...props}/>}
      <div className={styles.bar}>{(["default","set","priority"] as const).map((value,i)=>
        <AtlasButton key={value} disabled={value!=="default"&&!buttons.length} aria-pressed={mode===value} variant={mode===value?"secondary":"ghost"} onClick={()=>switchMode(value)}>
          {[t("Default","Стандартная"),t("Abilities","Способности"),t("Priorities","Приоритеты")][i]}</AtlasButton>)}</div>
      {!buttons.length&&<span role="status">{t("No supported abilities for these talents. Use the default rotation.","Для этих талантов нет доступных способностей в редакторе. Выберите стандартную ротацию.")}</span>}
      {conflict&&!!buttons.length&&<span role="alert">{t("Remove unavailable talents or their conditions before running.","Уберите недоступные таланты или условия с ними перед расчётом.")}</span>}
      {generator&&<div className={styles.bar} role="alert">
        {p?.spec==="devourer-demon-hunter"
          ?t("Void Ray needs Fury. Add a Fury generator.","Для «Луча Бездны» нужна ярость. Добавьте способность, которая её восполняет.")
          :t("This finisher needs combo points. Add a builder.","Для завершения серии нужны очки приёма. Добавьте способность, которая их накапливает.")}
        <AtlasButton size="sm" onClick={()=>toggle(generator.key)}>{t("Add ","Добавить ")+generator.name[ru?"ru":"en"]}</AtlasButton>
      </div>}
      {p&&<>
        <div className={styles.buttons}>{buttons.map(b=>{
          const selected=p.rules.some(r=>r.ability===b.key);
          return <AtlasTooltip key={b.key} content={hint(b.key,ru,spec)}><button type="button" disabled={selected&&p.rules.length===1} aria-pressed={selected} onClick={()=>toggle(b.key)}>
            <ResilientImage width={36} height={36} src={b.icon} alt=""/>{b.name[ru?"ru":"en"]}{selected?<Check/>:<Plus/>}
          </button></AtlasTooltip>;
        })}</div>
        {!p.rules.length&&<span role="alert">{t("Select at least one ability.","Выберите хотя бы одну способность.")}</span>}
        <details open={mode==="priority"||conflict}><summary>{mode==="priority"?t("Priority and conditions","Приоритет и условия"):t("Ability conditions","Условия применения")}</summary>
        <span className={styles.announcement} role="status">{announcement}</span>
        <ol className={styles.rows}
          onPointerMove={e=>{
            const current=grip.current;
            if(current?.pointer!==e.pointerId)return;
            current.moved=true;
            current.x=e.clientX;
            current.y=e.clientY;
            moveAtPointer();
          }}
          onLostPointerCapture={e=>{
            if(e.target!==e.currentTarget||grip.current?.pointer!==e.pointerId)return;
            grip.current=null;
            dragging(undefined);
          }}>{p.rules.map(row)}</ol></details>
        {supportsRaidTiming(edition,spec)&&<div className={styles.stack}>
          <label className={styles.bar}>{t("Mean queue delay","Средняя задержка очереди")}
            <AtlasSelect value={p.queueLagMs??""} onChange={event=>{
              const next={...p};
              const ms=Number(event.target.value);
              if(ms===50||ms===150||ms===300)next.queueLagMs=ms;
              else delete next.queueLagMs;
              set(next);
            }}>
              <option value="">{t("Engine default","По умолчанию")}</option>
              {[50,150,300].map(n=><option key={n} value={n}>{n+t(" ms"," мс")}</option>)}
            </AtlasSelect>
          </label>
          {p.queueLagMs&&<small>{t("Only affects queued actions. The delay varies from one action to the next.",
            "Только для действий в очереди. Задержка меняется от применения к применению.")}</small>}
          <label className={styles.bar}>{t("Event at 10 s","Событие на 10-й секунде")}
            <AtlasSelect value={p.invulnerableSeconds?"immune-"+p.invulnerableSeconds:p.movementYards??""} onChange={event=>{
              const next={...p};
              delete next.movementYards;
              delete next.invulnerableSeconds;
              const value=event.target.value;
              const yards=Number(value);
              if(yards===14||yards===28||yards===42)next.movementYards=yards;
              if(value.startsWith("immune-")){
                const seconds=Number(value.slice(7));
                if(seconds===3||seconds===6||seconds===10)next.invulnerableSeconds=seconds;
              }
              set(next);
            }}>
              <option value="">{t("No event","Без события")}</option>
              {[14,28,42].map(n=><option key={n} value={n}>{n+t(" yd away and back"," ярд. от цели и обратно")}</option>)}
              {[3,6,10].map(n=><option key={n} value={"immune-"+n}>{t("Main target immune for ","Неуязвимость цели на ")+n+t(" s"," с")}</option>)}
            </AtlasSelect>
          </label>
          {p.invulnerableSeconds&&<small>{t("The main target loses debuffs. Your cast is interrupted and you wait for that target, even when other enemies are present.",
            "Основная цель сбрасывает отрицательные эффекты. Применение прерывается. Персонаж ждёт эту цель, даже если рядом есть другие противники.")}</small>}
          {p.movementYards&&<small>{t("One trip. Speed affects travel time. Some attacks can still be used while moving.",
            "Одна пробежка. Время зависит от скорости передвижения. Некоторые атаки доступны на ходу.")}</small>}
        </div>}
        {edition==="forever"&&<label className={styles.bar}>{t("Reaction time","Время реакции")}
          <AtlasSelect value={p.reactionMs??""} onChange={event=>{
            const next={...p};
            if(event.target.value)next.reactionMs=Number(event.target.value);
            else delete next.reactionMs;
            set(next);
          }}>
            <option value="">{t("From profile","Из профиля")}</option>
            {[...new Set([50,100,150,200,250,300,500,750,1000,1500,...(p.reactionMs?[p.reactionMs]:[])])].sort((a,b)=>a-b).map(n=>
              <option key={n} value={n}>{n} {t("ms","мс")}</option>)}
          </AtlasSelect></label>}
        <details><summary>{t("Trinkets, consumables and buffs","Аксессуары, расходники и усиления")}</summary>
          <div className={styles.stack}>
            <AtlasCheckbox id={uid+"-trinkets"} checked={p.trinkets} onCheckedChange={trinkets=>update({trinkets})} label={t("Use active trinkets","Использовать активные аксессуары")}/>
            <AtlasCheckbox id={uid+"-consumes"} checked={p.consumables} onCheckedChange={consumables=>update({consumables})} label={edition==="forever"?t("Use imported consumables","Расходники из профиля"):t("Use consumables","Использовать расходники")}/>
            {policyBuffs[edition].map(b=><AtlasCheckbox key={b} id={uid+b} checked={p.buffs.includes(b)} label={label(b,ru)}
              onCheckedChange={yes=>update({buffs:yes?[...p.buffs,b]:p.buffs.filter(x=>x!==b)})}/>)}
          </div>
        </details>
      </>}
    </fieldset>}
  </details>;
}
