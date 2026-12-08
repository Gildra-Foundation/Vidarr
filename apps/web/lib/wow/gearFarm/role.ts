import type { FarmTarget } from "./types";

export function roleComparison(target: FarmTarget, role: string) {
  if (role !== "tank" && role !== "healer") return;
  if (target.verification !== "variant_verified" || !target.stats ||
      target.currentItemId && !target.currentItem?.stats) return;
  const metric = role === "tank" ? "stamina" : "intellect";
  const delta = (key: string) => {
    const value = (stats: Record<string, number>) => key === "intellect"
      ? stats.intellect ?? stats.agiint ?? stats.strint ?? stats.stragiint ?? 0 : stats[key] ?? 0;
    return value(target.stats!) - value(target.currentItem?.stats ?? {});
  };
  const gain = delta(metric);
  if (!Number.isFinite(gain) || gain <= 0) return;
  return { metric, gain, haste: delta("haste_rating"), mastery: delta("mastery_rating"),
    versatility: delta("versatility_rating"), crit: delta("crit_rating") } as const;
}
