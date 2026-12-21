import {foreverSlot, parseSlots, type Edition} from "./slots";

export function checkBudget(cost:number,budget:number) {
  if (![cost,budget].every(n=>Number.isSafeInteger(n) && n>=0) || cost>budget) throw new Error("over_budget");
}

export function checkScope(edition:Edition,selected:readonly string[],changed:readonly string[]) {
  const valid = new Set<string>(parseSlots(edition,selected));
  if (changed.some(slot=>!valid.has(slot))) throw new Error("slot_locked");
}

// Gain and margin must use the same units. Retail supplies percentage points
// from SimC. Paired Forever runs supply absolute DPS and a standard error.
export function confirmedGain(gain:number,margin95:number) {
  return Number.isFinite(gain) && Number.isFinite(margin95) && margin95>=0 && gain>margin95;
}

type ForeverResult = {dps:number;gain:number;gainStandardError:number;copper:number;
  purchases:{id:number;copper:number}[];changes:{slot:string}[]};

export function checkForeverResult(row:ForeverResult,slots:number[],budget:number) {
  checkBudget(row.copper,budget);
  const changes = row.changes.map(c=>foreverSlot(c.slot));
  checkScope("forever",slots.map(foreverSlot),changes);
  if (!Number.isFinite(row.dps) || row.dps<=0 || new Set(changes).size!==changes.length ||
      new Set(row.purchases.map(p=>p.id)).size!==row.purchases.length ||
      row.purchases.some(p=>!Number.isSafeInteger(p.copper)||p.copper<=0) ||
      row.purchases.reduce((n,p)=>n+p.copper,0)!==row.copper) throw new Error("invalid_receipt");
  return confirmedGain(row.gain,1.96*row.gainStandardError);
}

// Zero cost has no DPS/gold ratio. Compare the two accepted results directly.
type PricedResult = Pick<ForeverResult,"dps"|"copper">;
export function noPurchaseAdvantage(best?:PricedResult|null, paid?:PricedResult|null) {
  if (best?.copper!==0 || !paid || !Number.isSafeInteger(paid.copper) || paid.copper<=0 ||
      !Number.isFinite(best.dps) || !Number.isFinite(paid.dps) || best.dps<paid.dps) return null;
  return best.dps-paid.dps;
}
