import { rankGear } from "./auctionGearCore";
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
  return result;
}

type WeightedOption = Pick<AuctionGearOption, "candidate" | "variantKey" | "customization">;
export type AuctionWeightContext = { spec: string; equipped: ReadonlyMap<string, AuctionEquippedItem> };
const slots = new Set(["HEAD","NECK","SHOULDER","CHEST","WRIST","HANDS","WAIST","LEGS","FEET","BACK","FINGER_1","FINGER_2"]);
const known = new Set([...ratings, ...Object.values(primaryKeys).flat(), "armor", "stamina", "speed_rating", "leech_rating", "avoidance_rating"]);

// An ordering hint only. Never put a prediction into the native cache, a
// proof of dominance, the cost calculation, or a reported DPS comparison.
export function auctionWeightEstimator(baseline: GearPlanSimulation, context?: AuctionWeightContext) {
  const weights = readAuctionWeights(baseline.auctionWeightsV1);
  if (!context || !weights || weights.spec !== context.spec || baseline.iterations !== 100) return;
  const { primary, slopes, step } = weights;
  const equipped = context.equipped;
  const axes = [primary, ...ratings];
  function vector(stats: Record<string, number>) {
    if (Object.entries(stats).some(([k,v]) => !known.has(k) || !Number.isSafeInteger(v) || v < 0)) return;
    const active = primaryKeys[primary].filter(key => stats[key] > 0);
    if (active.length > 1) return;
    const values = [active.length ? stats[active[0]] : 0, ...ratings.map(key => stats[key] ?? 0)];
    return values.some(v => v > 0) ? values : undefined;
  }
  function changes(option: WeightedOption, evaluatingSockets: boolean) {
    const c = option.candidate;
    const worn = equipped.get(c.slotType);
    const r = c.variants.find(v => v.key === option.variantKey)?.resolution;
    if (!slots.has(c.slotType) || !worn?.stats || worn.effects?.length || option.customization ||
        c.constraints.setId || c.constraints.setName || !r?.stats || !r.nativeNoItemEffects || r.engine !== baseline.engine ||
        r.effects?.length || r.weapon || r.enhancements?.status !== "verified" || (!evaluatingSockets && r.enhancements.socketCount)) return;
    const before = vector(worn.stats), after = vector(r.stats);
    if (!before || !after) return;
    return after.map((value, i) => value - before[i]);
  }
  const residuals = weights.pairResiduals;
  const estimate = (selection: WeightedOption | WeightedOption[], extraRatings?: readonly number[]) => {
    const options = Array.isArray(selection) ? selection : [selection];
    const seen = new Set<string>();
    const net = axes.map(() => 0);
    for (const option of options) {
      const diff = changes(option, extraRatings !== undefined);
      if (!diff || seen.has(option.candidate.slotType)) return;
      seen.add(option.candidate.slotType);
      diff.forEach((amount, i) => { net[i] += amount; });
    }
    if (extraRatings) {
      if (extraRatings.length !== ratings.length || !extraRatings.every(Number.isSafeInteger)) return;
      extraRatings.forEach((value, i) => { net[i + 1] += value; });
    }
    // Net all replacements first. Losing and regaining the same rating
    // should cancel even when the two directional slopes differ.
    let delta = 0;
    for (const [i,key] of axes.entries()) {
      const change = Math.max(-step, Math.min(step, net[i]));
      delta += change * slopes[key][change < 0 ? 0 : 1];
    }
    if (residuals) {
      // Interpolate the measured diagonal only for simultaneous gains.
      // Do not reuse a positive pair for losses or count the same points
      // repeatedly when three or four ratings increase together.
      const gains = net.map(n => Math.max(0, Math.min(1, n / step)));
      const total = gains.slice(1).reduce((a,b) => a + b, 0);
      for (const { left, right, key } of ratingPairs) {
        const common = Math.min(gains[left], gains[right]);
        if (!common) continue;
        const others = total - Math.max(gains[left], gains[right]);
        delta += residuals[key] * common * common / Math.max(common, others);
      }
    }
    const score = baseline.dps + delta;
    return Number.isFinite(score) && score > 0 ? score : undefined;
  };
  return Object.assign((selection: WeightedOption | WeightedOption[]) => estimate(selection), { withRatings: estimate });
}

export function orderWeightedOffers(options: AuctionGearOption[], estimate: ReturnType<typeof auctionWeightEstimator>,
  baseline: number, objective?: "dps" | "value") {
  if (!estimate) return options;
  // Unknown effects keep their discovery positions, even when interleaved.
  const ranked: { option: AuctionGearOption; score: number }[] = [];
  const positions: number[] = [];
  options.forEach((option, i) => {
    const dps = estimate(option);
    if (dps === undefined) return;
    const gain = dps - baseline;
    positions.push(i);
    ranked.push({ option, score: objective === "value" && gain > 0 ? gain / option.costCopper : gain });
  });
  rankGear(ranked, entry => entry.score);
  const ordered = options.slice();
  positions.forEach((position,i) => { ordered[position] = ranked[i].option; });
  return ordered;
}
