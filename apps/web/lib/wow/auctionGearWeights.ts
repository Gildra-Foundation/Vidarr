import { gearNumbers, numericField } from "./auctionGearCore";
import type { AuctionEquippedItem, AuctionGearOption, GearPlanSimulation } from "./auctionGearTypes";

const ratings = ["crit_rating", "haste_rating", "mastery_rating", "versatility_rating"];
const ratingPairs = ratings.flatMap((a, i) => ratings.slice(i + 1).map((b, j) =>
  ({ key: a + "+" + b, left: i + 1, right: i + j + 2 })));
const primaryKeys = {
  strength: ["strength", "stragi", "strint", "stragiint"],
  agility: ["agility", "stragi", "agiint", "stragiint"],
  intellect: ["intellect", "strint", "agiint", "stragiint"],
};
export type AuctionWeights = {
  spec: string;
  primary: keyof typeof primaryKeys;
  step: number;
  slopes: Record<string, [number, number]>;
  pairResiduals?: Record<string, number>;
  ratingOrigin90V1?: number[];
};

// Only retain the five finite, signed pairs. Neither a missing/old worker nor
// an incomplete calibration should invalidate the original native measurement.
export function readAuctionWeights(raw: unknown): AuctionWeights | undefined {
  if (!raw || typeof raw !== "object") return;
  const { spec, primary, step, slopes } = raw as AuctionWeights;
  if (typeof spec !== "string" || !/^[a-z-]{1,64}$/.test(spec) || typeof primary !== "string" ||
      !Object.hasOwn(primaryKeys, primary) || step !== 150 || !slopes) return;
  const clean: AuctionWeights["slopes"] = {};
  for (const key of [primary, ...ratings]) {
    const pair = slopes[key];
    if (!Array.isArray(pair) || pair.length !== 2 || !pair.every(Number.isFinite)) return;
    clean[key] = [pair[0], pair[1]];
  }
  const result: AuctionWeights = { spec, primary, step, slopes: clean };
  const pairs = (raw as AuctionWeights).pairResiduals;
  if (pairs && ratingPairs.every(({ key }) => Number.isFinite(pairs[key]))) {
    result.pairResiduals = Object.fromEntries(ratingPairs.map(({ key }) => [key, pairs[key]]));
  }
  const origin = (raw as AuctionWeights).ratingOrigin90V1;
  if (result.pairResiduals && ["fury-warrior","fire-mage","shadow-priest"].includes(spec) &&
      Array.isArray(origin) && origin.length === 4 && ratings.every((_,i) => Number.isFinite(origin[i]) && origin[i]>=0))
    result.ratingOrigin90V1 = origin.slice();
  return result;
}

type WeightedOption = Pick<AuctionGearOption, "candidate" | "variantKey" | "customization">;
export type AuctionWeightContext = { spec: string; equipped: ReadonlyMap<string, AuctionEquippedItem> };
const slots = ["HEAD","NECK","SHOULDER","CHEST","WRIST","HANDS","WAIST","LEGS","FEET","BACK","FINGER_1","FINGER_2"];
export const auctionStatFields = ["strength","agility","intellect","stragi","strint","agiint","stragiint",
  ...ratings, "armor", "stamina", "speed_rating", "leech_rating", "avoidance_rating"];
const columns = new Map(auctionStatFields.map((key,i) => [key,i]));

function writeStats(row: Float64Array, offset: number, stats?: Record<string,number>) {
  if (!stats) return;
  for (const [key,x] of Object.entries(stats)) {
    const field = columns.get(key);
    if (field === undefined) { row[offset] = NaN; return; }
    row[offset + field] = numericField(x);
  }
}

// An ordering hint only. Never put a prediction into the native cache, a
// proof of dominance, the cost calculation, or a reported DPS comparison.
export function auctionWeightEstimator(baseline: GearPlanSimulation, context?: AuctionWeightContext) {
  const weights = readAuctionWeights(baseline.auctionWeightsV1);
  if (!context || !weights || weights.spec !== context.spec || baseline.iterations !== 100) return;
  const { primary, slopes, step } = weights;
  const origin = baseline.engine === "SimulationCraft 1210-01 · 18428cd" ? weights.ratingOrigin90V1 : undefined;
  // Fury's pair correction regressed on the independent mirrored grid.
  const additive = origin && weights.spec === "fury-warrior";
  const config = [baseline.dps,step,auctionStatFields.indexOf(primary),0,0,0,0,0,
    ...[primary,...ratings].flatMap(key => slopes[key]),
    ...(weights.pairResiduals ? ratingPairs.map(({key}) => additive ? 0 : weights.pairResiduals![key]) : [])];
  if (origin) config.push(...origin);
  const encode = (options: WeightedOption[]) => {
    const stride = 3 + 2 * columns.size;
    const rows = new Float64Array(options.length * stride);
    let offset = 0;
    for (const option of options) {
      const c = option.candidate, worn = context.equipped.get(c.slotType);
      const r = c.variants.find(v => v.key === option.variantKey)?.resolution;
      rows[offset] = slots.indexOf(c.slotType);
      rows[offset+1] = Number(Boolean(worn?.effects?.length || option.customization ||
        c.constraints.setId || c.constraints.setName || !r?.nativeNoItemEffects || r.engine !== baseline.engine ||
        r.effects?.length || r.weapon || r.enhancements?.status !== "verified"));
      rows[offset+2] = Number(Boolean(r?.enhancements?.status === "verified" && r.enhancements.socketCount));
      writeStats(rows,offset+3,worn?.stats);
      writeStats(rows,offset+3+columns.size,r?.stats);
      offset += stride;
    }
    return rows;
  };
  const predict = (rows:Float64Array,extraRatings?:readonly number[])=>{
    if (extraRatings !== undefined && extraRatings.length !== 4) return;
    config[3] = Number(extraRatings !== undefined);
    for (let i=0;i<4;i++) config[4+i] = extraRatings ? numericField(extraRatings[i]) : 0;
    return gearNumbers(14,rows,config,1)[0] as number | undefined;
  };
  const estimate = (selection: WeightedOption | WeightedOption[], extraRatings?: readonly number[]) =>
    predict(encode(Array.isArray(selection) ? selection : [selection]),extraRatings);
  const forRatings = (selection:WeightedOption[])=>{
    const fixed = encode(selection);
    return (ratings: number[])=>predict(fixed,ratings);
  };
  return Object.assign((selection: WeightedOption | WeightedOption[]) => estimate(selection), { withRatings: estimate, forRatings, encode, model: config.slice() });
}

export function orderWeightedOffers(options: AuctionGearOption[], estimate: ReturnType<typeof auctionWeightEstimator>,
  baseline: number, objective?: "dps" | "value") {
  if (!estimate) return options;
  // Unknown effects keep their discovery positions, even when interleaved.
  const rows: number[] = [], positions: number[] = [];
  options.forEach((option, i) => {
    const dps = estimate(option);
    if (dps === undefined) return;
    positions.push(i);
    rows.push(dps,option.costCopper);
  });
  if (positions.length < 2) return options.slice();
  const indices = gearNumbers(15,new Float64Array(rows),[baseline, Number(objective === "value")],positions.length);
  const ordered = options.slice();
  positions.forEach((position,i) => { ordered[position] = options[positions[indices[i]]]; });
  return ordered;
}
