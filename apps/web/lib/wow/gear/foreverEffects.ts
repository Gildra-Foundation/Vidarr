import {isUseItem} from "./foreverUse";
import regen from "@/data/wow/forever/picker-regen.json";
import raids from "@/data/wow/forever/raid-unverified.json";
import reviewed from "@/data/wow/forever/picker-effects.json";

// WoWSims stat_bonus_procs_auto_gen.go registers threat reduction for
// 14576 but leaves Corruption (18656) disabled because its rate is unknown.
// Book of the Dead registers a guardian, but its recorded damage is zero
// in the measured Fury preset. A registered handler alone cannot confirm it.
// Keep this separate from the generated list of items without any handler.
const partialByEngine:Readonly<Record<string,readonly number[]>> = {
  "3e8c0ec07c76c20a0ca36284ecfc42a236276aa2":[14576,13353],
};
const raidUnverified = new Set(raids.unverified);
const unverified = new Set([...reviewed.unverified,...(partialByEngine[reviewed.engine]??[])]);
// Each revision identifies a matched scorer and set comparator.
// Keep historical jobs and other unregistered effects distinguishable.
export const pairRates = "9d41fb062cec6ed1998a20ab24d83f02e7c7772e";
const corrected = new Set([...unverified].filter(id=>id!==14576&&id!==13408));
export const eyeRevision = "25715669b6084b513abc518950a487d22ebcf9bd";
const eyeCorrected = new Set(corrected);
eyeCorrected.delete(273840);
export function comparisonEngine(engine:string, effectRevision?:string) {
  return effectRevision ? engine+"+"+effectRevision : engine;
}
type Change = {oldItem?:{id?:number};item?:{id?:number}};

// A missing item-specific handler does not rule out a generic effect or a
// non-combat property. This is a scope note, never a correction to simulated DPS.
function affected(ids:ReadonlySet<number>, change:Change) {
  const old=ids.has(change.oldItem?.id??0);
  const next=ids.has(change.item?.id??0);
  if(old&&next) return "both";
  if(old) return "old";
  if(next) return "next";
}

export function effectScope(engine:string|undefined, change:Change, effectRevision?:string) {
  if(engine===raids.engine||engine===raids.previousEngine)return affected(raidUnverified,change);
  if(engine!==reviewed.engine) return;
  if(effectRevision===eyeRevision) return affected(eyeCorrected,change);
  return affected(effectRevision===pairRates?corrected:unverified,change);
}

// The pinned scorer only uses passive stats for these four use effects.
// Keep the broader warning when another unverified effect is also involved.
type NoticeCopy = Record<"old"|"next"|"both",string>;
export function effectNotice(engine:string|undefined, change:Change, revision:string|undefined,
  copy:{effects:NoticeCopy;missingUse:NoticeCopy}) {
  const scope=effectScope(engine,change,revision);
  if(!scope)return;
  const known=revision===eyeRevision||revision===pairRates;
  const useOnly=known&&(scope==="next"||isUseItem(change.oldItem?.id))&&(scope==="old"||isUseItem(change.item?.id));
  return {scope,text:(useOnly?copy.missingUse:copy.effects)[scope]};
}

const healthRegen = new Set(Object.keys(regen.hp5).map(Number));

const raidProcs = new Set([278250,278476]);
const raidRegen = new Set([...healthRegen,...raidProcs]);
export function regenScope(engine:string|undefined, change:Change) {
  if(engine===raids.previousEngine)return affected(raidRegen,change);
  if(engine===raids.engine)return affected(raidProcs,change);
  if(engine===regen.engine) return affected(healthRegen, change);
}

// The preset has its own rotation and equipment. Only flag the direction
// when both paired estimates separately clear their uncertainty bounds.
export function presetLoss(row:{gain:number;gainStandardError:number}, preset:{gain:number;standardError:number}) {
  return [row.gain,row.gainStandardError,preset.gain,preset.standardError].every(Number.isFinite)
    && row.gainStandardError>=0 && preset.standardError>=0
    && row.gain>1.96*row.gainStandardError && preset.gain < -1.96*preset.standardError;
}
