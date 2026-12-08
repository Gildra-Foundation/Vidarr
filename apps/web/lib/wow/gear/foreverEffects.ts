import regen from "@/data/wow/forever/picker-regen.json";
import reviewed from "@/data/wow/forever/picker-effects.json";

const unverified = new Set(reviewed.unverified);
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

export function effectScope(engine:string|undefined, change:Change) {
  if(engine===reviewed.engine) return affected(unverified, change);
}

const healthRegen = new Set(Object.keys(regen.hp5).map(Number));

export function regenScope(engine:string|undefined, change:Change) {
  if(engine===regen.engine) return affected(healthRegen, change);
}
