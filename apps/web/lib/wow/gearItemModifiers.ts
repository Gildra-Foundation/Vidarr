import { gearNumbers, numericField } from "./auctionGearCore";
export type AuctionModifier = {
  type: number;
  value: number;
};
function encode(modifiers: readonly AuctionModifier[]) {
  const values = new Float64Array(2*modifiers.length);
  for (let i=0;i<modifiers.length;i++) {
    values[2*i] = numericField(modifiers[i]?.type);
    values[2*i+1] = numericField(modifiers[i]?.value);
  }
  return values;
}

export function supportedAuctionModifiers(modifiers: AuctionModifier[]) {
  if (!Array.isArray(modifiers) || modifiers.length > 24) return false;
  if (!modifiers.length) return true;
  if (typeof window === "undefined") return Boolean(gearNumbers(30,encode(modifiers),[0],1)[0]);
  // Browser-only validation of a pasted SimC export. The server independently
  // checks all item modifiers in Rust, including exports accepted by the UI.
  if (modifiers.some(m => !m || typeof m !== "object")) return false;
  if (new Set(modifiers.map(m => m.type)).size !== modifiers.length) return false;
  return modifiers.every(m => Number.isSafeInteger(m.type) && Number.isSafeInteger(m.value) && m.value >= 0 && m.value <= 10_000_000 && (m.type === 9 ? m.value >= 1 && m.value <= 90 : m.type === 28 || m.type === 64 ? m.value > 0 : m.type === 29 || m.type === 30 ? [32, 36, 40, 49].includes(m.value) : m.type >= 38 && m.type <= 51));
}

// The pinned SimC item parser stores context in a discarded local variable.
export const usesAuditedItemParser = (engine: string) => / · 18428cd(?:3902412abc8ee274d19567d603e674e66)?$/.test(engine);
export const ignoresItemContext = usesAuditedItemParser;

export function validAuctionItemContext(contextId?: number) {
  return contextId === undefined || Number.isSafeInteger(contextId) && contextId >= 0 && contextId <= 10_000;
}

const jewelrySlots = new Set(["FINGER_1", "FINGER_2", "NECK", "finger1", "finger2", "neck"]);

/** Local SimC items apply these missives before decode_stats reads crafted_stats.
 * Each of their two type-25 operations replaces every occurrence of one remaining
 * placeholder. There are only two placeholder types, and no pinned bonus adds
 * either back. The paired rank markers below each contain just one type-0 no-op. */
export function auctionMissiveComparison(item: { bonusIds?: number[]; modifiers?: AuctionModifier[]; contextId?: number },
  slot: string, engine: string, physicalArmor = false) {
  const bonuses = item.bonusIds;
  const jewelry = jewelrySlots.has(slot);
  const mods = item.modifiers ?? [];
  if ((!jewelry && !physicalArmor) || !Array.isArray(bonuses) || bonuses.length>20 ||
      !ignoresItemContext(engine) || !validAuctionItemContext(item.contextId) || !Array.isArray(mods) || mods.length>24) return;
  const result = gearNumbers(30,encode(mods),[3,Number(jewelry),...bonuses.map(numericField)],1+bonuses.length+mods.length);
  if (!result.length) return;
  const first = 1+result[0];
  return {bonusIds:Array.from(result.subarray(1,first)),
    modifiers:item.modifiers ? Array.from(result.subarray(first),i=>mods[i]) : undefined};
}

export function verifiedAuctionDropCurve(modifiers: readonly AuctionModifier[], proof?: readonly number[]) {
  if (!Array.isArray(proof) || proof.length !== 3) return;
  return gearNumbers(30,encode(modifiers),[1,...proof.map(numericField)],1)[0] as number | undefined;
}

/** Uncertified options keep the worker's original modifier list and context. */
export function auctionNativeItemOptions(item: {contextId?: number; modifiers?: AuctionModifier[]}, engine: string, omitUnusedScaling = false, tuning?: readonly number[], curve?: readonly number[]) {
  const {contextId,modifiers} = item;
  const mods = modifiers ?? [];
  if (!validAuctionItemContext(contextId) || !ignoresItemContext(engine) ||
      !Array.isArray(mods) || mods.length>24) return {contextId,modifiers};
  const result = gearNumbers(30,encode(mods),[2,Number(omitUnusedScaling),
    ...(tuning?.length===2 ? tuning.map(numericField) : [NaN,NaN]),
    ...(Array.isArray(curve) && curve.length===3 ? curve.map(numericField) : [NaN,NaN,NaN])],2+mods.length);
  if (!result.length) return {contextId,modifiers};
  return { contextId:undefined,
    modifiers:result.length>2 ? Array.from(result.subarray(2),i=>mods[i]) : undefined,
    ...(result[0]>=0 ? {contentTuningCap:result[0]} : {}), ...(result[1]>=0 ? {dropCurveLevel:result[1]} : {}) };
}
