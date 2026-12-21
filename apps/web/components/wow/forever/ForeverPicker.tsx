"use client";
import {foreverControls} from "@/lib/wow/gear/foreverControls";
import {rotationSwap} from "@/lib/wow/gear/rotationSwaps";
import {CombatComparison,type CrossResult,type ReplayGoals} from "../shared/combat/CombatComparison";
import {CombatEditor,DurationPresets} from "../shared/combat/CombatEditor";
import {parseAuctionGearEncounter} from "@/lib/wow/auctionGearScenarios";
import {incompatibleTalents,parseCombatPolicy,type CombatPolicy,type CombatSetup} from "@/lib/wow/gear/combatPolicy";
import { defaultHouse, foreverCalibration, foreverEndpoint as endpoint, foreverFaction } from "@/lib/wow/gear/characterCalibration";
import { useAuctionCalibration } from "@/lib/wow/gear/useAuctionCalibration";
import type { Hero } from "@/lib/arcana/model";
import { AtlasSegmented } from "@gildra/atlas-ui/AtlasSegmented";
import { currentOwner, useArcana } from "@/lib/arcana/store";
import { ForeverSkeleton } from "./shared/ForeverStates";
import { DropSource } from "./DropSource";
import { useSearchParams } from "next/navigation";
import { rememberSearch, restoreSearch, validSlots } from "./foreverPickerRestore";
import { admit, QueueFull } from "@/lib/wow/gear/admit";
import { waitLabel } from "@/lib/wow/gearFarm/wait";
import {activation,activationParameters,isUseItem,type UseId} from "@/lib/wow/gear/foreverUse";
import {foreverUseCopy} from "./foreverUseCopy";
import {formatDps} from "@/lib/wow/gear/formatDps";
import {eyeRevision,pairRates,comparisonEngine,effectNotice,effectScope,regenScope,presetLoss} from "@/lib/wow/gear/foreverEffects";
import {foreverProgressId} from "@/lib/wow/gear/foreverProgress";
import {isRaidLocation,farmTimes,frequency,type FrequencyBook} from "@/lib/wow/gear/dropFrequency";
import {comparisonCopy} from "@/lib/wow/gear/comparisonCopy";
import {RouteJournal} from "../shared/RouteJournal";
import type {Destination} from "@/lib/wow/gear/routes";
import {GearComparison} from "../shared/GearComparison";
import type {Snapshot} from "@/lib/wow/gear/comparison";
import {foreverStorage} from "@/lib/wow/gear/foreverStorage";
import {parseSimcExport} from "@/lib/wow/gear/simcImport";
import {useProgress} from "@/lib/wow/gear/useProgress";
import {foreverWireSlots} from "@/lib/wow/gear/slots";
import {checkForeverResult,noPurchaseAdvantage} from "@/lib/wow/gear/recommendation";
import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { AtlasCheckbox, AtlasField, AtlasInput, AtlasSelect } from "@gildra/atlas-ui/AtlasField";
import { AtlasButton } from "@gildra/atlas-ui/AtlasButton";
import { AtlasTooltip } from "@gildra/atlas-ui/AtlasTooltip";
import { ResilientImage } from "@/components/media/ResilientImage";
import { foreverIconUrl, type ForeverRecord } from "@/lib/forever/database/contract";
import { RecordTooltip } from "./library/RecordTooltip";
import { AtlasSection } from "@gildra/atlas-ui/AtlasSection";
import { AuctionProgress } from "@/components/wow/shared/AuctionProgress";
import type { Lang } from "@/lib/i18n-paths";
import {instanceName} from "./instanceLocalization";
import {dropBossName} from "./dropBossNames";
import { foreverEmpty } from "@/lib/wow/gear/foreverOutcome";
import { foreverPickerCopy, pickerFailure } from "./foreverPickerCopy";
import styles from "./foreverPicker.module.css";

const names: Record<string, [string,string]> = {
  "druid-balance":["Balance druid","Друид, баланс"], "hunter-marksmanship":["Marksmanship hunter","Охотник, стрельба"],
  "mage-fire":["Fire mage","Маг, огонь"], "paladin-retribution":["Retribution paladin","Паладин, воздаяние"],
  "priest-shadow":["Shadow priest","Жрец, тьма"], "rogue-combat":["Combat rogue","Разбойник, бой"],
  "shaman-elemental":["Elemental shaman","Шаман, стихии"], "warlock-destruction":["Destruction warlock","Чернокнижник, разрушение"],
  "warrior-fury":["Fury warrior","Воин, неистовство"],
  "warrior-fury-orc-control":["Orc fury warrior","Воин-орк, неистовство"],
};
const rawStatRu: Record<string,string> = {
  Strength:"Сила",Agility:"Ловкость",Stamina:"Выносливость",Intellect:"Интеллект",HealingPower:"Сила исцеления",
  SpellDamage:"Урон заклинаний",ArcaneDamage:"Урон тайной магией",FireDamage:"Урон от огня",FrostDamage:"Урон от льда",
  HolyDamage:"Урон от светлой магии",NatureDamage:"Урон от сил природы",ShadowDamage:"Урон от тёмной магии",
  SpellPiercing:"Проникающая способность заклинаний",Spirit:"Дух",AttackPower:"Сила атаки",RangedAttackPower:"Сила атаки дальнего боя",
  FeralAttackPower:"Сила атаки в зверином облике",HitRating:"Рейтинг меткости",CritRating:"Рейтинг критического удара",
  HasteRating:"Рейтинг скорости",ArmorPenetration:"Пробивание брони",ExpertiseRating:"Рейтинг мастерства",DefenseRating:"Рейтинг защиты",
  BlockRating:"Рейтинг блока",BlockValue:"Величина блока",DodgeRating:"Рейтинг уклонения",ParryRating:"Рейтинг парирования",
  Armor:"Броня",BonusArmor:"Дополнительная броня",Health:"Здоровье",Mana:"Мана",MP5:"Мана за 5 секунд",
  ArcaneResistance:"Сопротивление тайной магии",FireResistance:"Сопротивление огню",FrostResistance:"Сопротивление льду",
  NatureResistance:"Сопротивление силам природы",ShadowResistance:"Сопротивление тёмной магии",PhysicalDamage:"Физический урон",
  ArmorNoMods:"Броня без модификаторов",
};
const pickerFormats: Record<Lang, Intl.NumberFormat[]> = { en: [], ru: [] };
function pickerNumber(lang: Lang, value: number, digits = 2) {
  const formatter = pickerFormats[lang][digits] ??= new Intl.NumberFormat(lang, { maximumFractionDigits: digits });
  return formatter.format(value);
}

function statName(field:string,lang:Lang) {
  const copy=foreverPickerCopy[lang];
  if(field==="MainHand") return copy.mainHand;
  if(field==="OffHand") return copy.offHand;
  if(field==="Ranged") return copy.ranged;
  const name=field.replace(/^Stat/,"");
  return lang==="ru" && rawStatRu[name] ? rawStatRu[name] : name.replace(/([a-z])([A-Z])/g,"$1 $2");
}


const slots: readonly string[] = foreverWireSlots;
// Decorative slot symbols, independent of the selected character's inventory.
const slotIcons = [
  "helmet_01.png","jewelry_necklace_01.png","shoulder_01.png","misc_cape_01.png","chest_chain_04.png",
  "bracer_02.png","gauntlets_06.png","belt_03.png","pants_03.png","boots_01.png",
  "jewelry_ring_08.png","jewelry_ring_09.png","misc_monsterscales_15.png","misc_monsterscales_15.png",
  "sword_13.png","shield_1h_raidbarrowc60_d_01.jpg","bow_1h_raidbarrowc60_d_01.jpg",
] as const satisfies readonly string[] & { length: typeof foreverWireSlots.length };
function foreverSlotLabel(slot:string,ru:boolean) {
  return ru?slotRu[slots.indexOf(slot)]??slot:slot.replace(/([a-z])([A-Z0-9])/g,"$1 $2");
}
const slotRu = ["Голова","Шея","Плечи","Спина","Грудь","Запястья","Кисти рук","Пояс","Ноги","Ступни","Кольцо 1","Кольцо 2","Аксессуар 1","Аксессуар 2","Правая рука","Левая рука","Дальний бой"];
type Location = {id:string;name:string;kind:"dungeon"|"raid";count:number;randomCount?:number};
type Options = { saved?:Saved[];signedIn?:boolean;locations?:Location[]; houses: {id:number; faction:number; name:string}[]; profiles: {id:string; faction:number}[]; latest?: string };
const encounters = {
  "single-target": { en:"Single target", ru:"Одна цель", seconds:120, targets:1 },
  aoe: { en:"Multiple targets", ru:"Несколько целей", seconds:60, targets:5 },
  execute: { en:"Execute phase", ru:"Фаза добивания", seconds:90, targets:1 },
};
type Scenario = keyof typeof encounters;
type Encounter = {scenario:Scenario; fightLengthSeconds:number; targets:number};
const scenarios = Object.keys(encounters) as Scenario[];
const preset = (scenario:Scenario):Encounter=>({scenario,fightLengthSeconds:encounters[scenario].seconds,targets:encounters[scenario].targets});
type Damage = {dps:number;gain:number};
type Comparison = Encounter & {baselineDps:number;bestDps:Damage;bestValue?:Damage};
type WornItem={id?:number;randomSuffix?:number;enchant?:number};
type Winner = { missingSummons?:("eskhandar"|"whelpling")[]; dps:number; gain:number; gainPerGold:number|null; gainStandardError:number; copper:number;
  purchases:{name:string;id:number;quantity:number;copper:number}[]; changes:{slot:string;name:string|null;oldName?:string;enchantName?:string;
    item?:WornItem;oldItem?:WornItem;acquisition?:string;sources?:{location:string;zone:string;boss:string;npcId:number|null;encounterId?:number;evidence:string}[]}[] };
type Weight = {stat:string;step:number;dpsPerUnit:number;standardError:number};
type SetThreshold = { name:string; id:number; count:number };
type SetEffect = {unavailable:true}|{unavailable?:false; gained:SetThreshold[]; lost:SetThreshold[];
  gain:number; standardError:number; withoutGain:number; iterations:number};
type NativeCheck = {unsupported:true;unavailable?:boolean}|{unsupported?:false;noIncomingMelee?:boolean;targetType?:1|2|3|4|6|8;bonusActive?:boolean;baseline:number;dps:number;gain:number;standardError:number;iterations:number;duration:number;preset:string;revision:string};
type Job = {comparisonKey?:string;rotationEncounter?:Encounter|{scenario:"profile";fightLengthSeconds:number;targets:number};combatPolicy?:CombatPolicy;baselineSE?:number;locations?:string[];randomProperties?:boolean;waitSeconds?:number;setEffects?:Partial<Record<"bestDps"|"bestValue",SetEffect>>;observedRates?:FrequencyBook;manualBags?:boolean;bankImport?:boolean;inventoryCount?:number;inventorySkipped?:number; engineRevision?:string;effectRevision?:string;scenarioKey?:string;baselineDps?:number;profileKey?:string;native?:NativeCheck;nativeValue?:NativeCheck;records?:Record<number,ForeverRecord|null>; source?:string; slots?:number[]; id:string; state:string; stage?:string; reason?:string; ahead:number; mode?:string; bestDps?:Winner|null; bestValue?:Winner|null;
  marketUpdated?:string; scored?:number; visited?:number; previewCount?:number; domainSize?:string; domainExhausted?:boolean;
  quickComparison?:{ bestDps:Winner; bestValue:Winner|null; scored:number };
  primary?:Encounter; comparisons?:Comparison[]; comparisonCount?:number; canResume?:boolean; expiresAt?:number;
  roundIterations?:number; roundTotal?:number; roundDone?:number; cut32?:number; cut100?:number;
  simulationFights?:number; cacheHits?:number; enhanced?:boolean; commodityUpdated?:string;
  weights?:Weight[]; weaponWeights?:Weight[]; weightsDone?:number; weightsTotal?:number; marketCounts?:Record<string,number>; house?:number; budgetCopper?:number };
const active = (j: Job|null) => j?.state === "running" || j?.state === "queued";

async function api<T>(url: string, method = "GET", data?: unknown): Promise<T> {
  const res = await fetch(url, { method, cache:"no-store", ...(data === undefined ? {} : {
    headers:{"Content-Type":"application/json"}, body:JSON.stringify(data) }) });
  const result = await res.json();
  if (res.status===429 && result.error==="Search queue is full") throw new QueueFull(result.error);
  if (!res.ok) throw new Error(result.error ?? String(res.status));
  return result;
}

// Jobs may belong to a different character. Copy only an explicit, compatible
// policy and preset, never the previous character, equipment or imported JSON.
function previousSetup(job:Job|null) {
  const encounter=job?.rotationEncounter;
  if(!job?.combatPolicy||job.state!=="done"||!encounter)return;
  try {
    const combatPolicy=parseCombatPolicy(job.combatPolicy,"forever");
    if(encounter.scenario==="profile")return {combatPolicy,encounter:undefined};
    return {combatPolicy,encounter:parseAuctionGearEncounter(encounter)};
  } catch {return;}
}

function comparisonGear(winner:Winner){
  return {
      dps:winner.dps,cost:winner.copper,gainSE:winner.gainStandardError,
      changes:winner.changes.map(c=>rotationSwap(c.slot,[c.name??"—",c.enchantName,c.item?.randomSuffix].filter(Boolean).join(" · "),
        c.item?.id??c.name,c.item?.randomSuffix,c.item?.enchant??c.enchantName))
  };
}

// Keep the original export in this mounted picker only. The worker clears it on completion.
export function rotationReplay(input:object){
  return async (ids:[string,string],goals:ReplayGoals)=>{
    const compareRotations=ids.map((id,i)=>goals[i]==="bestValue"?{id,goal:goals[i]}:id);
    type ReplayJob=Job & CrossResult;
    let task=await api<ReplayJob>(endpoint,"POST",{...input,compareRotations});
    const deadline=Date.now()+10*60*1000;
    while(active(task)&&Date.now()<deadline){
      await new Promise(resolve=>setTimeout(resolve,1500));
      task=await api<ReplayJob>(endpoint+"?id="+task.id);
    }
    if(task.state!=="done"||task.rows?.length!==2)throw new Error("Replay unavailable");
    return task;
  };
}

type Saved=Pick<Job,"id"|"manualBags"|"bankImport"|"engineRevision"|"effectRevision"|"scenarioKey"|"baselineDps"|"profileKey"|"bestDps"|"marketUpdated"|"slots"|"budgetCopper">&{label:string;created:number};
function snapshot(job:Saved,ru:boolean):Snapshot|undefined {
  const lang=ru?"ru":"en";
  const best=job.bestDps;
  if (!best||!job.engineRevision||!job.profileKey||!job.scenarioKey||!job.baselineDps)return;
  try {
    if (best.changes.length&&!checkForeverResult(best,job.slots??[],job.budgetCopper??0))return;
  } catch {return;}
  return {edition:"forever",engine:comparisonEngine(job.engineRevision,job.effectRevision),scenario:job.scenarioKey,profile:job.profileKey,
    baseline:job.baselineDps,dps:best.dps,cost:best.copper,asOf:job.marketUpdated??new Date(job.created*1000).toISOString(),
    changes:best.changes.map(c=>{
      const notice=effectNotice(job.engineRevision,c,job.effectRevision,foreverPickerCopy[lang]);
      return {name:[c.name,c.enchantName,notice?.text,regenScope(job.engineRevision,c)&&foreverPickerCopy[lang].regen].filter(Boolean).join(" · ")||"—",slot:c.slot,
      variant:JSON.stringify(c.item),source:c.sources?.map(r=>instanceName(r.zone,lang)+" · "+dropBossName(r,lang)+(c.item?.randomSuffix?" · "+foreverPickerCopy[lang].randomProperty:"")).join(" / ")||
        (c.acquisition==="owned"?comparisonCopy[lang].owned:c.acquisition==="market"?best.purchases.filter(p=>p.name===c.name).map(p=>"#"+p.id).join(", "):"—")};})};
}

function ForeverLibrary({initial,job,ru,open}:{initial:Saved[];job:Job|null;ru:boolean;open:(id:string)=>void}) {
  const [rows,setRows]=useState(initial),[name,setName]=useState(""),[busy,setBusy]=useState(false);
  const [chosen,setChosen]=useState<string[]>([]),[failed,setFailed]=useState(false);
  const [a,b]=chosen.map(id=>rows.find(x=>x.id===id));
  const left=a&&snapshot(a,ru),right=b&&snapshot(b,ru);
  async function change(savedId:string,label:string|null) {
    setBusy(true);setFailed(false);
    try {
      const result=await api<{saved:Saved[]}>(endpoint,"POST",{savedId,label});
      setRows(result.saved);setChosen(old=>old.filter(id=>result.saved.some(x=>x.id===id)));setName("");
    } catch {setFailed(true);} finally {setBusy(false);}
  }
  return <details className={styles.weights} data-forever-library>
    <summary>{comparisonCopy[ru?"ru":"en"].saved} · {rows.length} / 6</summary>
    <p>{comparisonCopy[ru?"ru":"en"].retention}</p>
    {job?.state==="done"&&rows.length<6&&!rows.some(x=>x.id===job.id)&&<>
      <AtlasInput aria-label={comparisonCopy[ru?"ru":"en"].name} maxLength={48} value={name} onChange={e=>setName(e.target.value)}/>
      <AtlasButton disabled={busy||!name.trim()} onClick={()=>void change(job.id,name)}>{comparisonCopy[ru?"ru":"en"].save}</AtlasButton></>}
    {rows.map(x=><div key={x.id} className={styles.saved}>
      <div className={styles.savedName}>
        <AtlasButton variant="ghost" disabled={busy||active(job)} onClick={()=>open(x.id)}>{x.label}</AtlasButton>
        {(x.bestDps?.missingSummons?.length||x.bestDps?.changes.some(c=>effectScope(x.engineRevision,c,x.effectRevision)))&&
          <small className={styles.note} data-saved-effects>{foreverPickerCopy[ru?"ru":"en"].effects.saved}</small>}
        {x.bestDps?.changes.some(c=>regenScope(x.engineRevision,c))&&
          <small className={styles.note} data-saved-regen>{foreverPickerCopy[ru?"ru":"en"].regen}</small>}
      </div>
      {x.bankImport&&<span>{foreverPickerCopy[ru?"ru":"en"].bankResult}</span>}
      {x.manualBags&&<span>{foreverPickerCopy[ru?"ru":"en"].manualSaved}</span>}
      {!!snapshot(x,ru)&&<AtlasCheckbox id={"fa-saved-"+x.id} label={comparisonCopy[ru?"ru":"en"].compare} checked={chosen.includes(x.id)}
        disabled={!chosen.includes(x.id)&&chosen.length===2} onCheckedChange={on=>setChosen(old=>on?[...old,x.id]:old.filter(id=>id!==x.id))}/>}
      <AtlasButton variant="ghost" disabled={busy} onClick={()=>void change(x.id,null)}>{comparisonCopy[ru?"ru":"en"].remove}</AtlasButton>
    </div>)}
    {left&&right&&a&&b&&<GearComparison left={{label:a.label,snapshot:left}} right={{label:b.label,snapshot:right}} ru={ru}/>}
    {failed&&<p role="alert">{comparisonCopy[ru?"ru":"en"].failed}</p>}
  </details>;
}

function SwapItem({name,record,lang,item}:{item?:WornItem;name?:string|null;record?:ForeverRecord|null;lang:Lang}) {
  if (!name) return <span aria-label={comparisonCopy[lang].empty}>—</span>;
  if (!record) return <span>{name}</span>;
  const label=item?.randomSuffix?name:record.name[lang]??name;
  const details=item?.randomSuffix?{...record,name:{en:name}}:record;
  return <AtlasTooltip content={<div className={styles.tip}><RecordTooltip record={details} lang={lang}/>
    {(item?.randomSuffix||item?.enchant)?<small>{foreverPickerCopy[lang].baseStats}</small>:null}</div>} focusable>
    <span className={styles.item} aria-label={label} role="img">
      <ResilientImage width={40} height={40} alt="" src={record.localIcon??foreverIconUrl(record.icon)} fallback={<span>{label}</span>}/>
    </span>
  </AtlasTooltip>;
}

function UsePreview({id,ru,equipped}:{id:UseId;ru:boolean;equipped:boolean}) {
  const {initial,max}=activationParameters(id);
  const [raw,setRaw]=useState(String(initial));
  const result=activation(id,raw);
  const copy=foreverUseCopy[ru?"ru":"en"];
  return <details data-use-preview={id} className={styles.times}>
    <summary>{equipped?copy.equipped:copy.next}</summary>
    <label><span>{copy.label[id]}</span><AtlasInput type="number" min={0} step={1} max={max} value={raw}
      aria-invalid={!result} onChange={event=>setRaw(event.target.value)}/></label>
    <output aria-live="polite">{copy.describe(result,max)}</output>
  </details>;
}

function Recommendation({ emptyMessage, engineRevision, effectRevision, row, freeLead, value, lang, finished, records,checks,native,setEffect,observedRates={} }: { emptyMessage?:string;engineRevision?:string;effectRevision?:string; freeLead?:number|null;setEffect?:SetEffect;native?:NativeCheck;observedRates?:FrequencyBook;checks?:ReturnType<typeof useProgress>;records?:Job["records"]; row?:Winner|null; value?:boolean; lang:Lang; finished:boolean }) {
  const ru=lang==="ru";
  const copy=foreverPickerCopy[lang];
  const fmt=(n:number,d=2)=>pickerNumber(lang,n,d);
  const gold=(n:number)=>fmt(n/10000,4)+copy.gold;
  const signed=(n:number)=>(n>0?"+":"")+formatDps(n,lang);
  const [minutes,setMinutes]=useState<Record<string,string>>({});
  const {attempts,estimates}=farmTimes(observedRates,finished&&row?row.changes:[],minutes,checks?.done??[]);
  const slotLabel=(slot:string)=>foreverSlotLabel(slot,ru);
  const content = !row ? <p>{finished ? emptyMessage ?? copy.noGain :
      copy.waiting}</p> : <>
      <strong>{value ? formatDps(row.gainPerGold ?? 0,lang,4)+copy.dpsPerGold : fmt(row.dps)+" DPS"}</strong>
      <p>{row.gain>=0?"+":""}{formatDps(row.gain,lang)} DPS {row.gainStandardError>0 && <span title={copy.gainError}>± {formatDps(row.gainStandardError,lang)}</span>} · {gold(row.copper)}</p>
      {row.missingSummons?.map(pet=><p className={styles.note} key={pet} data-missing-summon={pet}>
        {copy.missingSummons[pet]}
      </p>)}
      {row.changes.length ? <ul>{row.changes.map(c=>{
        const progressId=foreverProgressId(c.item);
        const notice=effectNotice(engineRevision,c,effectRevision,copy);
        const regen=regenScope(engineRevision,c);
        return <li key={c.slot}>{slotLabel(c.slot)} · <span className={styles.swap}>
          <SwapItem item={c.oldItem} name={c.oldName} record={c.oldItem?.id?records?.[c.oldItem.id]:null} lang={lang}/> →
          <SwapItem item={c.item} name={c.name} record={c.item?.id?records?.[c.item.id]:null} lang={lang}/>
        </span>{c.enchantName && <strong className={styles.enchant}> · {c.enchantName}</strong>}
        {notice&&<div data-item-effects={notice.scope} className={styles.note}>{notice.text}</div>}
        {finished&&notice&&(effectRevision===eyeRevision||effectRevision===pairRates)&&
          [c.oldItem?.id,c.item?.id].map((id,index)=>isUseItem(id)&&
            <UsePreview key={index+"-"+id} id={id} equipped={index===0} ru={ru}/>)}
        {regen&&<div data-item-regen={regen} className={styles.note}>{copy.regen}</div>}
        {c.item?.randomSuffix&&c.acquisition==="loot"&&<div data-conditional-roll={c.item.randomSuffix}>
          {copy.randomChance}
        </div>}
        {c.sources?.map(route=>{
          const sample=frequency(observedRates,route,c.item);
          return <div key={route.location+(route.npcId??route.encounterId??route.boss)}><DropSource href={route.evidence}>
            {instanceName(route.zone,lang)} · {dropBossName(route,lang)}</DropSource>
            {!sample&&isRaidLocation(route.location)&&!c.item?.randomSuffix&&<small> · {copy.unknownRate}</small>}
            {sample&&<> · {sample.rare&&<span data-rare-kill>{copy.rareKill} </span>}<DropSource data-drop-rate href={sample.href}
              aria-label={!("kills" in sample) ? (sample.provider==="Wowhead"?"":sample.provider+" · ")+fmt(sample.percent)+"%" :
                copy.observed+" "+fmt(sample.percent)+"% · "+fmt(sample.kills)+" "+copy.kills}>
              {"provider" in sample&&sample.provider!=="Wowhead"&&sample.provider+" · "}
              {fmt(sample.percent)}%{"seen" in sample&&"provider" in sample&&" ("+sample.seen+"/"+sample.kills+")"}</DropSource></>}
          </div>;
        })}
        {finished && checks && progressId && c.acquisition!=="owned" && <AtlasCheckbox id={"fa-done-"+(value?"value":"dps")+c.slot}
          label={comparisonCopy[ru?"ru":"en"].obtained} disabled={checks.busy} checked={checks.done.includes(progressId)}
          onCheckedChange={()=>checks.toggle(progressId)}/>}
        {c.acquisition==="owned" && <small> · {comparisonCopy[ru?"ru":"en"].owned}</small>}
      </li>;})}</ul> :
        <p>{copy.equipped}</p>}
      {attempts.size>0&&<details data-drop-times className={styles.times}>
        <summary>{copy.farmTime}</summary>
        <p>{copy.farmBasis}</p>
        {[...attempts].map(([key,route])=><label key={key}>
          <span>{dropBossName(route,lang)} · {route.rare?copy.rareMinutes:copy.attemptMinutes}</span>
          <AtlasInput type="number" min={1} max={1440} step={1} value={minutes[key]??""}
            onChange={event=>{const value=event.target.value;setMinutes(prev=>({...prev,[key]:value}));}}/>
        </label>)}
        <ol aria-live="polite">{estimates.map(({key,source,slot,sample,mean})=>
          <li key={key+"-"+slot}>{slotLabel(slot)} · {dropBossName(source,lang)}
            {mean!==null&&<> · <b>{copy.average} {fmt(mean,1)} {copy.min}</b></>}
            <div><DropSource href={sample.href}>
              {(!("provider" in sample)||sample.provider!=="Wowhead") && (("provider" in sample ? sample.provider : "seen" in sample ? "Azeroth.wiki" : "NeverFF")+" · ")}{fmt(sample.percent)}%{!("kills" in sample) ? null : "seen" in sample
              ? <> · <span data-drop-counts>{copy.drops} {fmt(sample.seen)} / {fmt(sample.kills)}</span></>
              : <> · {fmt(sample.kills)} {copy.kills}</>}</DropSource></div>
            {"seen" in sample&&<div data-drop-interval>{copy.interval} · {fmt(sample.lower,3)}–{fmt(sample.upper,3)}%</div>}
          </li>)}</ol>
      </details>}
      {finished&&row.changes.length>0&&setEffect&&(setEffect.unavailable
        ? <p data-set-unavailable>{copy.setUnavailable}</p>
        : <details data-set-effect={value?"value":"dps"}>
          <summary>{copy.setContribution} · {Math.abs(setEffect.gain)<=1.96*setEffect.standardError
            ? copy.setUncertain : signed(setEffect.gain)+" DPS"}</summary>
          {setEffect.gained.map(b=><p key={b.id+"-"+b.count}>{copy.setGained} · {b.name} ×{b.count}</p>)}
          {setEffect.lost.map(b=><p key={b.id+"-"+b.count}>{copy.setLost} · {b.name} ×{b.count}</p>)}
          <p>{copy.setWithout} · {signed(setEffect.withoutGain)} DPS</p>
          <p>{copy.setIncluded} · {signed(setEffect.gain)} ± {formatDps(setEffect.standardError,lang)} DPS</p>
          <p>WoWSims · {fmt(setEffect.iterations)} {copy.presetFights}</p>
        </details>)}
      {finished&&native&&<details data-native-check={value?"value":"dps"}>
        <summary>{!native.unsupported&&presetLoss(row,native)?copy.presetLoss:copy.presetCheck}</summary>
        {native.unsupported?<p>{native.unavailable
          ? (copy.presetUnavailable)
          : (copy.presetUnsupported)}</p>:<>
          <p data-native-profile>{names[native.preset]?.[ru?1:0]??"ForeverSims"} · {fmt(native.duration)} {copy.secondsShort} · {fmt(native.iterations)} {copy.presetFights}</p>
          {native.targetType && typeof native.bonusActive==="boolean" && <p data-creature-bonus>
            {copy.targets[native.targetType]} · {native.bonusActive ? copy.bonusOn : copy.bonusOff}
          </p>}
          <p>{fmt(native.baseline)} → {fmt(native.dps)} DPS · Δ {formatDps(native.gain,lang)} ± {formatDps(native.standardError,lang)}</p>
          <p>{native.noIncomingMelee ? copy.presetNoHits : copy.presetCaveat}</p>
        </>}
      </details>}
      {!!row.purchases.length && <details><summary>{copy.buyouts}</summary><ul>{row.purchases.map(p=>
        <li key={p.id}>{p.name} ×{p.quantity} · {gold(p.copper)}</li>)}</ul></details>}
    </>;
  return <article className={styles.result}>
    {freeLead!=null && row ? <>
      <h3>{copy.paidComparison}</h3>
      <details data-paid-alternative>
        <summary>{gold(row.copper)} · {fmt(freeLead)==="0" ? copy.matchesFree :
          (ru?"на ":"")+fmt(freeLead)+" "+copy.belowFree}</summary>
        {content}
      </details>
    </> : <><h3>{value ? copy.bestValue : copy.bestDps}</h3>{content}</>}
  </article>;
}

export function ForeverPicker({lang}:{lang:Lang}) {
  const dungeon = useSearchParams().get("dungeon");
  return <PickerForm key={dungeon} lang={lang} dungeon={dungeon} />;
}

export function PickerForm({lang,dungeon,hero}:{lang:Lang;dungeon:string|null;hero?:Hero}) {
  const copy=foreverPickerCopy[lang];
  const ru=lang==="ru";
  const t=useMemo(()=>(en:string,ruText:string)=>ru?ruText:en,[ru]);
  const encounterName=(e:Encounter)=>encounters[e.scenario][ru?"ru":"en"]+" · "+e.fightLengthSeconds+t(" s"," с")+
    (e.scenario==="aoe"?" × "+e.targets:"");
  const [scenario,setScenario]=useState<Scenario|"profile">("profile");
  const [seconds,setSeconds]=useState("120"), [targets,setTargets]=useState("1");
  const [compare,setCompare]=useState<Scenario[]>([]);
  const primary=scenario==="profile"?undefined:{scenario,fightLengthSeconds:Number(seconds),targets:Number(targets)};
  const sameAsPrimary=(name:Scenario)=>primary?.scenario===name && primary.fightLengthSeconds===encounters[name].seconds && primary.targets===encounters[name].targets;
  const [options,setOptions]=useState<Options|null>(null);
  const {account} = useArcana();
  const forever = hero ?? account.forever;
  const heroKey = hero ? "arcana:"+currentOwner()+":"+hero.id : undefined;
  const [choice,choose] = useState<string>();
  const useMain = !!forever?.profile && (choice===undefined || choice==="main");
  const demo = hero || useMain ? "" : choice==="main" ? "" : choice??"warrior-fury";
  const [preferredHouse,setHouse]=useState(0), [budget,setBudget]=useState("10000");
  const [inventory,setInventory]=useState("");
  const [confirmedBags,setConfirmedBags]=useState(false);
  const storage=useMemo(()=>foreverStorage(inventory),[inventory]);
  function resetImport(next:File|null) {
    setFile(next);
    setInventory("");
    setConfirmedBags(false);
  }
  const [upload,setFile]=useState<File|null>(null),
 [selected,setSelected]=useState<number[]>([]), [mode,setMode]=useState("quick");
  const file = useMemo(()=>useMain && forever ? new File([JSON.stringify(forever.profile)],"profile.json",{type:"application/json"}) : upload,[useMain,forever,upload]);
  const [loaded,setLoaded]=useState<{file:File; profile:unknown}>();
  useEffect(()=>{
    if(!upload||upload.size>250*1024)return;
    let active=true;
    void upload.text().then(text=>{if(active)setLoaded({file:upload,profile:JSON.parse(text)});}).catch(()=>{});
    return ()=>{active=false;};
  },[upload]);
  type Warrior={name?:string;dpsWarrior?:object;talentsString?:string};
  const sourceProfile=(useMain?forever?.profile:loaded?.file===upload?loaded?.profile:undefined) as
    {player?:Warrior;raid?:{parties?:{players?:Warrior[]}[]}}|undefined;
  const actor=sourceProfile?.raid?.parties?.[0]?.players?.[0]??sourceProfile?.player;
  const fury=demo==="warrior-fury"||(!demo&&actor?.dpsWarrior&&typeof actor.talentsString==="string"&&
    /^[0-5]*-[0-5]{17}1(?:-[0-5]*)?$/.test(actor.talentsString));
  const rotationSpec=fury?"warrior-fury":demo?(Object.hasOwn(foreverControls,demo)?demo:undefined):
    Object.keys(foreverControls).find(id=>actor&&foreverControls[id].actor in actor&&foreverControls[id].talents===actor.talentsString);
  const character=demo?"demo:"+demo:useMain?"hero:"+forever?.id:"file:"+(actor?.name||upload?.name);
  const scope=JSON.stringify([character,rotationSpec,demo?null:actor?.talentsString]);
  const [rotation,changeRotation]=useState<{scope:string;policy?:CombatPolicy}>();
  const combatPolicy=rotationSpec&&rotation?.scope===scope?rotation.policy:undefined;
  const invalidPolicy=combatPolicy?.rules.length===0||incompatibleTalents(combatPolicy,demo?undefined:actor?.talentsString);
  const [editorVersion,resetEditor]=useState(0);
  function applySetup(next:CombatSetup){
    changeRotation({scope,policy:next.combatPolicy});
    setScenario(next.encounter?.scenario??"profile");
    if(next.encounter){setSeconds(String(next.encounter.fightLengthSeconds));setTargets(String(next.encounter.targets));}
  }
  const [submitted,setSubmitted]=useState<{id:string;replay:ReturnType<typeof rotationReplay>}>();
  const [job,setJob]=useState<Job|null>(null), [jobId,setJobId]=useState(""), [busy,setBusy]=useState(false);
  const [error,setError]=useState(""), [reload,setReload]=useState({openCurrent:false});
  const stopWaiting=useRef<(()=>void)|null>(null);
  const [waiting,setWaiting]=useState(false);
  const pendingSlots=useRef<string | undefined>(undefined);
  const mounted=useRef(false);
  useEffect(()=>{
    mounted.current=true;
    return ()=>{mounted.current=false;stopWaiting.current?.();};
  },[]);
  const failure=pickerFailure(error,lang);
  const [source,setSource]=useState("market");
  function changeSource(next:string) {
    setSource(next);
    if (next==="loot" && mode==="enhanced") setMode("full");
  }
  const [randomProperties,setRandomProperties]=useState(false);
  const [locations,setLocations]=useState<string[]>([]);
  const available=useMemo(()=>options?.locations?.filter(x=>x.count>0)??[],[options]);
  const groups=useMemo(()=>[true,false].map(raid=>({
    raid, places:available.filter(x=>(x.kind==="raid")===raid),
  })),[available]);
  const hasRolls=source!=="market"&&available.some(x=>locations.includes(x.id)&&x.randomCount);
  const faction=useMain ? foreverFaction(forever?.profile) : options?.profiles.find(x=>x.id===demo)?.faction;
  useEffect(()=>{
    let live=true;
    api<Options>(endpoint).then(async o=>{
      if(!live) return;
      const availableIds = new Set(o.locations?.filter(x=>x.count>0).map(x=>x.id));
      const guide = !reload.openCurrent && dungeon && o.locations?.some(x=>x.id===dungeon && x.kind==="dungeon" && x.count>0) ? dungeon : null;
      const restored = useMain && !heroKey && !reload.openCurrent ? null : await restoreSearch(o.latest,guide,async id=>{
        if(!live) return null;
        try { return await api<Job>(endpoint+"?id="+encodeURIComponent(id)); }
        catch(e) {
          const message=(e as Error).message;
          if(message==="Search not found" || message.includes("browser session")) return null;
          throw e;
        }
      }, reload.openCurrent ? undefined : heroKey);
      if(!live) return;
      setOptions(o);
      const previous = restored?.job;
      if (!previous && useMain) {setJob(null);setJobId("");}
      const places = previous?.locations?.filter(id=>availableIds.has(id)) ?? [];
      if(guide && !places.length) places.push(guide);
      setSource(!places.length ? "market" : previous?.source==="combined" ? "combined" : "loot");
      setLocations(places);
      setRandomProperties(!!previous?.randomProperties);
      pendingSlots.current = restored?.slots ? undefined : previous?.id;
      setSelected(restored?.slots ?? (guide ? slots.map((_,i)=>i) : []));
      if(previous) {
        if(previous.mode) setMode(previous.enhanced ? "enhanced" : previous.mode);
        if(previous.house) setHouse(previous.house);
        if(previous.source!=="loot" && previous.budgetCopper!=null) setBudget(String(previous.budgetCopper/10000));
        setJob(previous);
        setJobId(previous.id);
      }
    }).catch(e=>{if(live) setError(e.message)});
    return ()=>{live=false};
  },[reload,dungeon,useMain,forever?.id,heroKey]);
  const validHouses=options?.houses.filter(h=>!faction||h.faction===faction||h.faction===3)??[];
  const house=validHouses.some(h=>h.id===preferredHouse)?preferredHouse:
    (validHouses.find(h=>h.id===defaultHouse(faction))??validHouses[0])?.id??0;
  // A restored completed job is already loaded. Only poll active or newly opened searches.
  const pollId = job?.id===jobId && !active(job) ? "" : jobId;
  // Prepare saved characters and explicitly chosen demos only. Files and
  // inventory remain in the browser until the player submits the search.
  const prepareProfile = useMain && options?.signedIn ? forever?.profile : undefined;
  const prepareDemo = demo && choice === demo ? demo : undefined;
  const eligible = !invalidPolicy && options && house && source==="market" && Number(budget)>0 && !busy && !pollId &&
    (prepareProfile || prepareDemo);
  useAuctionCalibration(endpoint, !options && !error ? undefined : eligible ? foreverCalibration({
    profile:prepareProfile, demo:prepareDemo, house, budgetGold:Number(budget), encounter:primary, combatPolicy,
  }) : null);
  useEffect(()=>{
    if(!pollId) return;
    let live=true, timer:ReturnType<typeof setTimeout>;
    const started=Date.now();
    async function read() {
      try {
        const j=await api<Job>(endpoint+"?id="+pollId);
        if(!live) return;
        if (pendingSlots.current === pollId && validSlots(j.slots)) {
          pendingSlots.current = undefined;
          setSelected(j.slots);
        }
        setJob(j); setError("");
        const age=Date.now()-started;
        if(active(j))timer=setTimeout(read,age<3500?400:age<8000?800:1500);
      } catch(e) {
        if(!live) return;
        const message=(e as Error).message;
        if(message==="Search not found" || message.includes("browser session")) {
          setJobId(""); setJob(null);
        } else { setError(message); timer=setTimeout(read,4000); }
      }
    }
    void read();
    return ()=>{live=false;clearTimeout(timer)};
  },[pollId]);
  async function submit(event:FormEvent) {
    event.preventDefault(); setBusy(true); setError("");
    try {
      if(!demo && (!file||file.size>250*1024)) throw new Error(t("Select a WoWSims JSON up to 250 KiB.","Выберите JSON WoWSims до 250 КиБ."));
      const profile=demo?undefined:JSON.parse(await file!.text());
      let owned;
      if(!demo && inventory.trim()) {
        if(storage) {
          const name=(profile?.raid?profile.raid.parties?.[0]?.players?.[0]:profile?.player)?.name;
          if(typeof name!=="string"||!name.trim()) throw new Error(copy.namedProfile);
          if(!confirmedBags) throw new Error(copy.confirmOwner);
          if(storage.kind==="invalid")throw new Error(copy.bagError);
          if(storage.kind==="bank"){
            if(storage.name.toLowerCase()!==name.toLowerCase())throw new Error(copy.bankMismatch);
            owned={...storage.data,confirmed:true};
          }else owned={format:"wowsims-bags",edition:"forever",name,confirmed:true,export:storage.data};
        } else owned=parseSimcExport(inventory,"forever");
      }
      if(invalidPolicy)throw new Error(t("Check your selected abilities.","Проверьте выбранные способности."));
      const body={combatPolicy:combatPolicy?parseCombatPolicy(combatPolicy,"forever"):undefined,source,locations:source==="market"?[]:locations,house,budgetGold:Number(budget),mode:mode==="enhanced"?"full":mode,
        ...(hasRolls&&randomProperties?{randomProperties:true}:{}),enhanced:mode==="enhanced",slots:selected,encounter:primary,compareScenarios:compare.filter(x=>!sameAsPrimary(x)).map(preset),
        ...(demo?{demo}:{profile,inventory:owned})};
      const j=await admit(()=>api<Job>(endpoint,"POST",body),ms=>new Promise<boolean>(resolve=>{
        if(!mounted.current){resolve(false);return;}
        setWaiting(true);
        const finish=(retry:boolean)=>{
          clearTimeout(timer);
          stopWaiting.current=null;
          if(mounted.current)setWaiting(false);
          resolve(retry && mounted.current);
        };
        const timer=setTimeout(()=>finish(true),ms);
        stopWaiting.current=()=>finish(false);
      }));
      if(!j)return;
      setSubmitted({id:j.id,replay:rotationReplay({...body,combatPolicy:undefined})});
      rememberSearch(dungeon && body.locations.includes(dungeon) ? dungeon : "",j.id,selected,heroKey);
      setJob(j); setJobId(j.id);
    } catch(e) {setError((e as Error).message)} finally {setBusy(false)}
  }
  async function resume() {
    setBusy(true); setError("");
    try {
      const j=await api<Job>(endpoint,"POST",{resume:jobId});
      if(job?.slots) rememberSearch(dungeon && job.locations?.includes(dungeon) ? dungeon : "",j.id,job.slots,heroKey);
      setJob(j); setJobId(j.id);
    } catch(e) {
      setError((e as Error).message==="Search unavailable or prices expired" ?
        t("Prices or search settings have changed. Start a new search.","Цены или настройки расчёта изменились. Запустите новый подбор."):(e as Error).message);
    } finally {setBusy(false)}
  }
  async function cancel() {
    setBusy(true);
    try { setJob(await api<Job>(endpoint+"?id="+jobId,"DELETE")); }
    catch(e) {setError((e as Error).message)} finally {setBusy(false)}
  }
  const stage=job?.stage==="done"&&active(job)?t("Checking the result","Перепроверяем результат"):job?.state==="queued"?t("Queue position","Место в очереди")+" · "+((job.ahead??0)+1)+waitLabel(job.waitSeconds,lang==="ru"):
    job?.stage==="market"?t("Loading buyouts","Загружаем цены выкупа"):job?.stage==="weights"?t("Measuring stat weights","Измеряем веса характеристик"):
    job?.stage==="weaponWeights"?t("Measuring weapon DPS by hand","Проверяем вес урона оружия по рукам"):
    job?.stage==="sets"?t("Checking set bonuses","Проверяем бонусы комплектов"):
    job?.stage==="compare"?t("Comparing the leading loadouts","Сравниваем лучшие сборки в разных боях"):
    job?.stage==="simulate" && job.mode==="quick" && job.roundIterations ?
      (job.roundIterations===750?t("Verifying finalists","Проверяем финалистов"):t("Screening loadouts","Отбираем сборки"))+
      " · "+job.roundIterations+t(" fights"," боёв"):
    job?.stage==="simulate"?t("Simulating affordable loadouts","Проверяем сборки в бюджете"):t("Checking the character","Проверяем персонажа");
  const total=job?.mode==="quick"?job.previewCount:Number(job?.domainSize);
  const progress=job?.stage==="weights"&&job.weightsTotal?{completed:job.weightsDone??0,total:job.weightsTotal}:
    job?.stage==="compare"&&job.comparisonCount?{completed:job.comparisons?.length??0,total:job.comparisonCount}:
    job?.stage==="simulate"&&job.mode==="quick"&&job.roundTotal?{completed:job.roundDone??0,total:job.roundTotal}:
    job?.stage==="simulate"&&total&&Number.isSafeInteger(total)?{completed:job.visited??0,total}:null;
  const unresolved=Object.entries(job?.marketCounts??{}).filter(([k])=>k.startsWith("unresolved")).reduce((n,[,v])=>n+v,0);
  const pending=active(job);
  const [expiredJob,setExpiredJob]=useState("");
  const expires=job?.marketUpdated?job.expiresAt:undefined;
  const displayed=job?.id;
  useEffect(()=>{
    if(!expires||!displayed)return;
    const timer=setTimeout(()=>setExpiredJob(displayed),Math.max(0,expires*1000-Date.now()));
    return ()=>clearTimeout(timer);
  },[displayed,expires]);
  const historical=!!expires&&expiredJob===displayed;
  const quick=job?.state==="done" && job.domainExhausted ? job.quickComparison : undefined;
  const gap=quick && job?.bestDps ? job.bestDps.dps-quick.bestDps.dps : 0;
  const number=(n:number,digits=2)=>pickerNumber(lang,n,digits);
  function accepted(row?:Winner|null) {
    if (!row?.changes.length || (row.copper>0 && (pending || historical))) return null;
    try {
      return checkForeverResult(row,job?.slots??[],job?.budgetCopper??0) ? row : null;
    } catch { return null; }
  }
  const previous=previousSetup(job);
  const reusable=previous&&previous.combatPolicy.spec===rotationSpec&&
    !incompatibleTalents(previous.combatPolicy,demo?undefined:actor?.talentsString)?previous:undefined;
  const bestDps=accepted(job?.bestDps), bestValue=accepted(job?.bestValue);
  const checks=useProgress("forever",options?.signedIn?job?.profileKey??"":"");
  const destinations=new Map<string,Destination>();
  if(job?.state==="done")for(const change of bestDps?.changes??[]) {
    const id=foreverProgressId(change.item);
    if(!id||checks.done.includes(id))continue;
    for(const src of change.sources??[]) {
      const place=destinations.get(src.location)??{id:src.location,name:instanceName(src.zone,lang),items:[]};
      if(!place.items.some(x=>x.id===id))place.items.push({id,name:change.name??String(id)});
      destinations.set(src.location,place);
    }
  }
  const measured=[...(job?.weights??[]),...(job?.weaponWeights??[])];
  // Job progress updates several times a second. Keep the unchanged controls mounted.
  const locationGrid=useMemo(()=><>
        {source!=="market" && <fieldset className={styles.pick}>
          <legend>{t("Locations","Локации")} · {locations.length}</legend>
          <AtlasButton type="button" variant="ghost" onClick={()=>setLocations(locations.length===available.length?[]:available.map(x=>x.id))}>
            {locations.length===available.length?t("Clear locations","Снять все локации"):t("Select all locations","Выбрать все локации")}
          </AtlasButton>
          {groups.map(({raid,places})=>{
            if(!places.length)return null;
            const ids=places.map(x=>x.id);
            const all=ids.every(id=>locations.includes(id));
            return <div key={String(raid)} className={styles.places} data-kind={raid?"raid":"dungeon"}>
              <AtlasButton type="button" variant="ghost" aria-pressed={all} onClick={()=>setLocations(old=>
                all?old.filter(id=>!ids.includes(id)):[...new Set([...old,...ids])])}>
                {raid?t("Raids","Рейды"):t("Dungeons","Подземелья")} · {ids.filter(id=>locations.includes(id)).length}/{ids.length}
              </AtlasButton>
              {places.map(x=><AtlasCheckbox key={x.id} id={"fa-location-"+x.id}
                label={instanceName(x.name,lang)} checked={locations.includes(x.id)}
                onCheckedChange={on=>setLocations(old=>on?[...old,x.id]:old.filter(id=>id!==x.id))}/>)}
            </div>;
          })}
          {hasRolls&&<AtlasCheckbox id="fa-random-properties" checked={randomProperties}
            label={copy.randomOption}
            onCheckedChange={setRandomProperties}/>}
          {options?.locations?.some(x=>!x.count) && <p className={styles.note}>
            {t("Awaiting verified drops","Ждём подтверждения добычи")} · {options.locations.filter(x=>!x.count).map(x=>instanceName(x.name,lang)).join(", ")}
          </p>}
        </fieldset>}
  </>,[source,locations,available,groups,lang,hasRolls,randomProperties,options,copy,t,setLocations,setRandomProperties]);
  const slotGrid=useMemo(()=>
        <fieldset className={styles.pick} id="fa-slots">
          <legend>{t("Slots","Слоты")} · {selected.length}/{slots.length}</legend>
          <div className={styles.tiles}>
            {slots.map((name,i)=><AtlasCheckbox key={name} className={styles.tile} id={"fa-slot-"+i}
              label={<><img alt="" width={32} height={32} src={"/images/wow/forever/icons/raid/inv_"+slotIcons[i]}/>
                {ru?slotRu[i]:name.replace(/([a-z])([A-Z0-9])/g,"$1 $2")}</>}
              checked={selected.includes(i)} onCheckedChange={on=>{pendingSlots.current=undefined; setSelected(old=>on?[...old,i]:old.filter(x=>x!==i));}}/>)}
            <AtlasButton type="button" variant="ghost" onClick={()=>{pendingSlots.current=undefined; setSelected(selected.length===slots.length?[]:slots.map((_,i)=>i));}}>
              {selected.length===slots.length?t("Clear all slots","Снять все слоты"):t("Select all slots","Выбрать все слоты")}
            </AtlasButton>
          </div>
        </fieldset>
  ,[ru,selected,t,setSelected]);
  const action=!options ? t("Loading…","Загрузка…") : busy||pending ? t("Searching…","Идёт поиск…")
    : !demo&&!file ? t("Choose a file","Выберите файл")
    : !demo&&storage&&!confirmedBags ? t("Confirm inventory","Подтвердите вещи")
    : source!=="market"&&!locations.length ? t("Select a location","Выберите локацию")
    : !selected.length ? t("Select slots","Выберите слоты") : t("Find gear","Подобрать экипировку");
  if (!options && !error) return <AtlasSection id="auction-search">
    <ForeverSkeleton lang={lang} count={5} />
  </AtlasSection>;
  return <div className={styles.body}>
    <AtlasSection id="auction-search">
      <form className={styles.form} inert={!options} onSubmit={submit}>
        {!hero && <AtlasField className={styles.wide} htmlFor="fa-profile" label={t("Character","Персонаж")}>
          <AtlasSelect id="fa-profile" disabled={!options} value={useMain?"main":demo} onChange={e=>{resetImport(null);choose(e.target.value);}}>
            {!options && <option value={demo}>{t("Loading…","Загрузка…")}</option>}
            {forever && <option value="main">{forever.name} · {forever.realm}</option>}
            <option value="">{t("Import my WoWSims JSON","Загрузить свой JSON WoWSims")}</option>
            {(options?.profiles??[]).map(x=><option key={x.id} value={x.id}>{t("Example","Пример")} · {names[x.id]?.[ru?1:0]??x.id}</option>)}
          </AtlasSelect>
        </AtlasField>}
        {!demo && !useMain && <AtlasField className={styles.wide} htmlFor="fa-file" label={t("WoWSims JSON","Файл WoWSims")} hint={t("Include equipment, an explicit APL rotation and encounter settings.","Включите экипировку, ротацию с явным списком действий APL и настройки боя.")}>
          <input required id="fa-file" type="file" accept=".json,application/json" onChange={e=>resetImport(e.target.files?.[0]??null)} />
        </AtlasField>}
        {!demo && file && <details className={styles.compare}>
          <summary>{t("Add bags and bank","Добавить сумки и банк")}</summary>
          <p><a download href="/downloads/WowArcanaForever-1.0.0.zip">{copy.bankAddon}</a> · {copy.bankCommand} <code>/warcanabank</code></p>
          <p>{copy.bagHint}</p>
          <textarea id="fa-inventory" aria-label={copy.bagLabel} maxLength={262144}
            value={inventory} onChange={e=>{setInventory(e.target.value);setConfirmedBags(false);}} style={{width:"100%"}}/>
          {storage?.kind==="invalid"&&<p role="alert">{copy.bagError}</p>}
          {storage&&storage.kind!=="invalid"&&<>
            {storage.kind==="bank"?<p data-bank-preview><bdi>{storage.name} · {storage.realm}</bdi>
              <br/>{copy.bags} · {storage.bags} / {copy.bank} · {storage.bank}</p>:<p>{copy.bagMissing}</p>}
            <AtlasCheckbox id="fa-confirm-bags" checked={confirmedBags} onCheckedChange={setConfirmedBags}
              label={storage.kind==="bank"?copy.bankConfirm:copy.bagConfirm}/>
          </>}
        </details>}
        {hero ? <AtlasSegmented fullWidth className={styles.wide} value={source}
          aria-label={t("Where to look","Где искать")} onValueChange={changeSource}
          options={[
            {value:"market",label:t("Auction","Аукцион")},
            {value:"loot",label:t("Dungeons and raids","Подземелья и рейды")},
            {value:"combined",label:t("Both","Вместе")},
          ]} /> : <AtlasField className={styles.wide} htmlFor="fa-source" label={t("Where to look","Где искать")}>
          <AtlasSelect id="fa-source" value={source} onChange={e=>changeSource(e.target.value)}>
            <option value="market">{t("Auction house","Аукцион")}</option>
            <option value="loot">{t("Dungeons and raids","Подземелья и рейды")}</option>
            <option value="combined">{t("Auction house and drops","Аукцион и добыча")}</option>
          </AtlasSelect>
        </AtlasField>}
        {source!=="loot" && <>
        <AtlasField htmlFor="fa-market" label={t("EU · Normal","EU · Обычные миры")}>
          <AtlasSelect id="fa-market" value={house} onChange={e=>setHouse(Number(e.target.value))}>
            {!options && <option value={0}>{t("Loading markets…","Загружаем аукционы…")}</option>}
            {options?.houses.filter(h=>!faction||h.faction===faction||h.faction===3).map(h=><option key={h.id} value={h.id}>
              {ru?["","Альянс","Орда","Нейтральный"][h.faction]:h.name} · {h.id}
            </option>)}
          </AtlasSelect>
        </AtlasField>
        <AtlasField htmlFor="fa-budget" label={t("Budget, gold","Бюджет, золото")}>
          <AtlasInput id="fa-budget" type="number" min={0} max={10000000} step={1} required value={budget} onChange={e=>setBudget(e.target.value)} />
        </AtlasField>
        </>}
        {locationGrid}
        {slotGrid}
        <AtlasField htmlFor="fa-mode" label={copy.searchMode} hint={mode==="quick"?undefined:
          mode==="enhanced"?t("Includes enchants, armor kits and scopes. May take hours.",
            "С чарами, накладками и прицелами. Может занять часы."):copy.fullHint}>
          <AtlasSelect id="fa-mode" value={mode} onChange={e=>setMode(e.target.value)}>
            <option value="quick">{t("Estimate","Оценка")}</option>
            <option value="full">{t("Full","Полный")}</option>
            {source!=="loot" && <option value="enhanced">{t("Full + enchants","Полный + чары")}</option>}
          </AtlasSelect>
        </AtlasField>
        <AtlasField htmlFor="fa-scenario" label={t("Main encounter","Основной бой")}>
          <AtlasSelect id="fa-scenario" value={scenario} onChange={e=>{
            const name=e.target.value as typeof scenario;
            setScenario(name);
            if(name!=="profile"){
              setSeconds(String(encounters[name].seconds)); setTargets(String(encounters[name].targets));
            }
          }}>
            <option value="profile">{t("Profile","Из профиля")}</option>
            {scenarios.map(name=><option key={name} value={name}>{encounters[name][ru?"ru":"en"]}</option>)}
          </AtlasSelect>
        </AtlasField>
        {scenario!=="profile" && <AtlasField htmlFor="fa-seconds" label={t("Duration in seconds","Длительность в секундах")}>
          <AtlasInput id="fa-seconds" type="number" required min={30} max={600} value={seconds} onChange={e=>setSeconds(e.target.value)}/>
        </AtlasField>}
        {scenario==="aoe" && <AtlasField htmlFor="fa-targets" label={t("Targets","Число целей")}>
          <AtlasInput id="fa-targets" type="number" required min={1} max={8} value={targets} onChange={e=>setTargets(e.target.value)}/>
        </AtlasField>}
        <div className={styles.wide}><DurationPresets ru={ru} value={primary?.fightLengthSeconds} set={n=>{
          if(scenario==="profile"){setScenario("single-target");setTargets("1");}setSeconds(String(n));
        }}/></div>
        {rotationSpec&&<CombatEditor spec={rotationSpec} key={scope+":"+editorVersion} character={character} edition="forever" ru={ru} talents={demo?undefined:actor?.talentsString}
          signedIn={!!options?.signedIn} locked={busy||pending} combatPolicy={combatPolicy} encounter={primary}
          onChange={applySetup}/>}
        <details className={styles.compare}>
          <summary>{t("Compare encounters","Сравнить бои")}</summary>
          <div>{scenarios.filter(x=>!sameAsPrimary(x)).map(name=>
            <AtlasCheckbox key={name} id={"fa-compare-"+name} label={encounterName(preset(name))} checked={compare.includes(name)}
              onCheckedChange={checked=>setCompare(old=>checked?[...old,name]:old.filter(x=>x!==name))}/>)}</div>
        </details>
        <div className={styles.action}><AtlasButton type="submit" variant="primary" disabled={!!invalidPolicy||(!demo&&(!file||!!storage&&!confirmedBags))||!options||!selected.length||(source!=="loot"&&!house)||(source!=="market"&&!locations.length)||busy||pending}>{action}</AtlasButton></div>
      </form>
      {waiting && <div className={styles.action} data-admission>
        <span role="status">{t("Queue full. Retrying automatically…","Очередь заполнена. Повторим автоматически…")}</span>
        <AtlasButton variant="ghost" onClick={()=>stopWaiting.current?.()}>{t("Stop waiting","Не ждать")}</AtlasButton>
      </div>}
      {error && <p role="alert">{failure.text} {(!options||failure.open) &&
        <AtlasButton variant="ghost" onClick={()=>{setError("");setReload({openCurrent:!!failure.open})}}>
          {failure.open??t("Retry","Повторить")}
        </AtlasButton>}</p>}
    </AtlasSection>
    {job && <AtlasSection id="auction-results" title={pending?t("Best so far","Лучшие на данный момент"):t("Search results","Результаты подбора")}>
      {pending ? <div className={styles.status}><AuctionProgress key={job.id} stageKey={(job.stage??job.state)+String(job.roundIterations??"")} locale={lang} label={stage} counted={progress}/>
        <AtlasButton variant="secondary" disabled={busy} onClick={cancel}>{t("Stop search","Остановить")}</AtlasButton></div> :
        <p role="status">{job.state==="done"?(job.domainExhausted?t("All eligible combinations checked.","Проверены все допустимые сочетания."):
          t("Quick search complete.","Быстрый подбор завершён.")):t("Search incomplete.","Поиск не завершён.")} {job.reason==="Auction offers changed. Run the search again." ? t(job.reason,"Лоты изменились. Запустите поиск заново.")
          : job.reason==="Auction listings unavailable. Choose another auction house." ? t(job.reason,"Список лотов недоступен. Выберите другой аукцион.")
          : job.reason==="Enhancement prices unavailable. Try without enhancements." ? t(job.reason,"Цены на улучшения недоступны. Попробуйте без чар и камней.")
          : job.reason}</p>}
      {!pending && job.canResume && <AtlasButton variant="secondary" disabled={busy} onClick={resume}>
        {t("Resume search","Продолжить подбор")}</AtlasButton>}
      {job.state==="done"&&job.rotationEncounter&&<div data-result-rotation>
        <p>{t("Rotation used","Ротация в расчёте")} · {job.combatPolicy
          ?!previous?t("Unsupported configuration","Настройки не поддерживаются"):
            previous.combatPolicy.mode==="priority"?t("My priorities","Мои приоритеты"):t("My abilities","Мои способности")
          :t("Default","Стандартная")}
          {job.rotationEncounter.scenario==="profile"&&" · "+t("Imported encounter","Бой из профиля")+" · "+job.rotationEncounter.fightLengthSeconds+t(" s"," с")+" × "+job.rotationEncounter.targets}</p>
        {previous&&(reusable?<AtlasButton size="sm" disabled={busy||pending} onClick={()=>{
          applySetup(reusable);
          resetEditor(v=>v+1);
          document.getElementById("fa-scenario")?.focus();
        }}>{reusable.encounter?t("Copy rotation and encounter to form","Перенести ротацию и бой в форму"):
          t("Copy rotation and use current profile encounter","Перенести ротацию и взять бой из текущего профиля")}</AtlasButton>:
          <small>{t("Select a compatible specialization and talents to reuse this rotation.",
            "Для переноса ротации выберите совместимую специализацию и таланты.")}</small>)}
      </div>}
      {job.primary && <p>{t("Main encounter","Основной бой")} · {encounterName(job.primary)}</p>}
      {job.mode==="full" && job.domainSize && <p>{t("Combinations visited","Просмотрено сочетаний")} · {(job.visited??0).toLocaleString(lang)} / {BigInt(job.domainSize).toLocaleString(lang)}</p>}
      {job.bankImport&&<p data-bank-import>{copy.bankResult}</p>}
      {job.manualBags&&<p data-manual-bags>{copy.bagResult}</p>}
      {((job.inventoryCount??0)+(job.inventorySkipped??0)>0)&&<p>{t("Owned copies","Свои вещи")} · {job.inventoryCount} / {t("Skipped","Пропущено")} · {job.inventorySkipped}</p>}
      {job.marketUpdated && <p>{t("Prices","Цены")} · EU {job.house} · {new Date(job.marketUpdated).toLocaleString(lang)}
        {job.commodityUpdated && job.commodityUpdated!==job.marketUpdated && <> · {t("Enhancements","Улучшения")} {new Date(job.commodityUpdated).toLocaleString(lang)}</>}
        {historical && <strong> · {t("Historical prices. Search again to check availability.","Цены устарели. Запустите подбор заново для проверки лотов.")}</strong>}
        {job.expiresAt && !historical && <> · {t("Valid until","Действуют до")} {new Date(job.expiresAt*1000).toLocaleTimeString(lang)}</>}</p>}
      {(pending||job.state==="done")&&<div className={styles.results}><Recommendation emptyMessage={historical && job.bestDps?.copper ? t("Refresh auction prices to verify this purchase.","Обновите цены повторным поиском.") : foreverEmpty(job,lang)} engineRevision={job.engineRevision} effectRevision={job.effectRevision} key={job.id+"-dps"} checks={options?.signedIn?checks:undefined} observedRates={job.observedRates} records={job.records} lang={lang} native={job.native} setEffect={job.setEffects?.bestDps} row={bestDps} finished={job.state==="done"}/>{job.source!=="loot" && <Recommendation emptyMessage={historical ? t("Refresh auction prices to verify this purchase.","Обновите цены повторным поиском.") : t("No paid upgrade confirmed.","Платного улучшения не найдено.")} engineRevision={job.engineRevision} effectRevision={job.effectRevision} key={job.id+"-value"} checks={options?.signedIn?checks:undefined} observedRates={job.observedRates} records={job.records} lang={lang} native={job.nativeValue} setEffect={job.setEffects?.bestValue} row={bestValue} freeLead={noPurchaseAdvantage(bestDps,bestValue)} finished={job.state==="done"} value/>}</div>}
      {job.scored!==undefined && <p>{t("Verified loadouts","Проверено сборок")} · {job.scored.toLocaleString(lang)}
        {job.mode==="quick" && !!(job.cut32||job.cut100) && <> · {t("Screened out","Отсеяно")} {((job.cut32??0)+(job.cut100??0)).toLocaleString(lang)}</>}
        {job.simulationFights!==undefined && <> · {t("Loadout fights","Боёв для сборок")} {job.simulationFights.toLocaleString(lang)}</>}</p>}
      <RouteJournal sync={options?.signedIn&&job.profileKey?checks:undefined} key={job.id} ru={ru} places={[...destinations.values()]}/>
      {checks.failed && <p role="status">{t("Review the latest checks and retry.","Проверьте отметки и повторите изменение.")}</p>}
      {quick && job.bestDps && <div className={styles.weights}>
        <table className={styles.modeTable}><caption>{copy.compareTitle}</caption>
          <thead><tr><th scope="col">{copy.searchMode}</th><th scope="col">{copy.quickMode}</th>
            <th scope="col">{copy.fullMode}</th></tr></thead>
          <tbody>{[
            [copy.verified, number(quick.scored??0), number(job.scored??0)],
            [copy.bestDps, number(quick.bestDps.dps), number(job.bestDps.dps)],
            [copy.priceGold, number(quick.bestDps.copper/10000,4), number(job.bestDps.copper/10000,4)],
            [copy.bestPerGold, ...[quick,job].map(result=>result.bestValue?.gainPerGold!=null
              ? number(result.bestValue.gainPerGold,4) : "—")],
          ].map(([label,fast,full])=><tr key={label}>
            <th scope="row">{label}</th><td>{fast}</td><td>{full}</td>
          </tr>)}</tbody>
        </table>
        <p>{gap>0 ? <>
          {copy.quickGap} {number(gap,4)} DPS ({number(100*gap/job.bestDps.dps,3)}%)
        </> : copy.sameMaximum}</p>
      </div>}
      {!!job.comparisons?.length && <div className={styles.weights}>
        <table><caption>{t("DPS in other encounters","DPS в других боях")}</caption>
          <thead><tr><th>{t("Encounter","Бой")}</th><th>{t("Equipped","Сейчас")}</th><th>{t("Highest DPS","Максимум DPS")}</th>
            <th>{t("Best value","Выгода за золото")}</th></tr></thead>
          <tbody>{job.comparisons.map(row=><tr key={encounterName(row)}><th scope="row">{encounterName(row)}</th>
            <td>{number(row.baselineDps)}</td>
            {[row.bestDps,row.bestValue].map((d,i)=><td key={i}>{d?<>{number(d.dps)}
              <small> ({d.gain>0?"+":""}{number(d.gain)})</small></>:"—"}</td>)}</tr>)}</tbody>
        </table></div>}
      {!!measured.length && <details className={styles.weights}><summary>{t("Stat weights for this character","Веса характеристик этого персонажа")}</summary>
        <p>{t("DPS gained per point when adding 4 or 14 points to this character. ± shows one standard error across paired fights.",
          "Прирост DPS за единицу при добавлении 4 или 14 очков к текущей сборке. Знак ± показывает стандартную ошибку по парным боям.")}</p>
        <table><thead><tr><th>{t("Stat","Характеристика")}</th><th>+4</th><th>+14</th></tr></thead>
          <tbody>{[...new Set(measured.map(w=>w.stat))].map(stat=><tr key={stat}><th scope="row">{statName(stat,lang)}</th>
            {[4,14].map(step=>{
              const w=measured.find(x=>x.stat===stat && x.step===step);
              return <td key={step}>{w ? <>{formatDps(w.dpsPerUnit,lang,3)}<small> ± {formatDps(w.standardError,lang,3)}</small></> : "—"}</td>;
            })}</tr>)}</tbody></table>
      </details>}
      {!!unresolved && <p className={styles.note}>{t("Listings excluded because their exact item variant is unknown","Пропущено лотов, у которых не удалось определить точную версию предмета")} · {unresolved.toLocaleString(lang)}</p>}
    </AtlasSection>}
    <CombatComparison slotName={slot=>foreverSlotLabel(slot,ru)} edition="forever" ru={ru} result={job?.state==="done"&&(!job.combatPolicy||previous)&&job.comparisonKey&&job.rotationEncounter&&job.bestDps&&job.baselineDps!==undefined?{
      jobId:job.id,replay:submitted?.id===job.id?submitted.replay:undefined,
      scope:JSON.stringify([job.comparisonKey,job.engineRevision,job.effectRevision]),market:job.marketUpdated,
      policy:previous?.combatPolicy,encounter:job.rotationEncounter,baseline:job.baselineDps,se:job.baselineSE,
      ...comparisonGear(job.bestDps),
      valueSet:job.source!=="loot"&&bestValue?comparisonGear(bestValue):undefined,
    }:undefined}/>
    {options?.saved&&<ForeverLibrary initial={options.saved} job={job} ru={ru} open={setJobId}/>}
  </div>;
}
