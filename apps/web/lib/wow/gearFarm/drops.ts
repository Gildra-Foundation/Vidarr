import type { FarmSeason } from "./season";
import type { FarmActivity } from "./types";

// Midnight S2. Vault ranks are a separate what-if schedule, not evidence
// of unlocks. https://www.method.gg/guides/wow-midnight-season-2-great-vault-reward-item-levels-and-upgrade-track
export function vaultRank(key: number) {
  if (!Number.isInteger(key) || key < 2 || key > 99) return;
  return key >= 10 ? { group: 618, rank: 1 } : { group: 617, rank: key >= 7 ? 4 : key >= 6 ? 3 : key >= 4 ? 2 : 1 };
}
function dropTrack(activity: FarmActivity, sequence: number, rare: boolean) {
  const { difficulty, difficultyId, mythicKeyLevel: key } = activity;
  if (activity.group === "raid") {
    const entry = ({
      "raid-finder": [17, 4, 615], normal: [14, 3, 616], heroic: [15, 5, 617], mythic: [16, 6, 618],
      world: [17, 4, 615],
    } as Record<string, number[]>)[difficulty];
    if (!entry || entry[0] !== difficultyId || sequence < 1 || sequence > 4 || !Number.isInteger(sequence)) return;
    if (difficulty === "mythic" && sequence === 4) return { contextId: 6, bonusId: 13848, level: 344 };
    if (activity.vault) {
      if (difficulty === "world") return;
      return { contextId: entry[1], group: Math.min(618, entry[2] + 1), rank: difficulty === "mythic" ? 6 : 1 };
    }
    return { contextId: entry[1], group: entry[2], rank: sequence + (rare ? 2 : 0) };
  }
  if (activity.vault) {
    if (difficulty === "mythic" && difficultyId === 23) return {contextId: 23, group: 616, rank: 4};
    const track = difficulty === "mythic-plus" && difficultyId === 8 && key && vaultRank(key);
    return track ? {contextId: 16, ...track} : undefined;
  }
  if (difficulty === "normal" && difficultyId === 1) return { contextId: 1, bonusId: 13661, level: 259 };
  if (difficulty === "heroic" && difficultyId === 2) return { contextId: 2, bonusId: 13354, level: 276 };
  if (difficulty === "mythic" && difficultyId === 23) return { contextId: 23, group: 616, rank: 1 };
  if (difficulty !== "mythic-plus" || difficultyId !== 8 || !key || !Number.isInteger(key) || key < 2 || key > 99) return;
  if (key < 6) return { contextId: 16, group: 616, rank: Math.max(2, key - 1) };
  return { contextId: 16, group: 617, rank: Math.min(3, Math.floor(key / 2) - 2) };
}

export function seasonDrop(data: FarmSeason, activity: FarmActivity, encounterId: number, itemId: number, level: number, tokenId?: number) {
  const instance = activity.journalInstanceId;
  if (!instance || activity.access !== "level_condition_met" || level < 81 || level > 90) return;
  const item = data.items.get(itemId);
  const encounter = data.instances.get(instance)?.encounters.find(e => e.id === encounterId);
  const token = tokenId ? data.items.get(tokenId) : undefined;
  if (tokenId && (instance !== 1320 || !token?.contains?.includes(itemId) || !item?.itemSetId)) return;
  const source = (token ?? item)?.sources?.find(s => s.instanceId === instance && s.encounterId === encounterId);
  if (!item || !encounter || !source || item.slotItemSequenceOffsets || ![2, 4].includes(item.itemClass)) return;
  if (activity.group === "dungeon") {
    const roster = activity.difficulty === "mythic-plus" ? -1 : -32;
    if (!data.instances.get(roster)?.encounters.some(e => e.id === instance) ||
        !item.sources?.some(s => s.instanceId === roster && s.encounterId === instance)) return;
  } else if (instance !== (activity.difficulty === "world" ? 1317 : 1320)) return;
  // The set family marks the exchange and is absent from the bonus
  // table. Preserve it for native resolution, never use it to infer level.
  const extras = item.bonusLists ?? [];
  const family = (id: number) => token && id >= 13690 && id <= 13694;
  if (extras.length > 8 || extras.some(id => !Number.isSafeInteger(id) || (!family(id) && (!data.bonuses[id] || data.bonuses[id].itemLevel)))) return;
  if (level < 90) {
    if (activity.group !== "dungeon" || activity.difficulty !== "normal" || activity.difficultyId !== 1) return;
    const curve = data.bonuses[13660]?.dropLevelCurve;
    if (curve?.squishEra !== 2 || curve.curveId !== 109508 || curve.offset !== 6) return;
    const point = data.curves[curve.curveId]?.points.find(p => p.playerLevel === level);
    if (!point || !Number.isInteger(point.itemLevel)) return;
    return { contextId: 17, bonusIds: [13660, ...extras], expectedLevel: point.itemLevel + curve.offset, item };
  }
  const slots: Record<number,string> = {1:"head",3:"shoulder",5:"chest",20:"chest",7:"legs",10:"hands"};
  const offset = token?.slotItemSequenceOffsets ? token.slotItemSequenceOffsets[slots[item.inventoryType]] : 0;
  if (!Number.isInteger(offset)) return;
  const drop = dropTrack(activity, (encounter.itemSequenceLevel ?? 0) + offset, source.veryRare === true);
  if (!drop) return;
  const rank = drop.group ? data.tracks[drop.group]?.find(r => r.level === drop.rank && r.group === drop.group && r.seasonId === 37) : undefined;
  const id = drop.bonusId ?? rank?.bonusId;
  if (!id) return;
  const bonus = data.bonuses[id];
  if (!bonus || bonus.id !== id || bonus.itemLevel?.squishEra !== 2 || bonus.itemLevel.amount !== (drop.level ?? rank?.itemLevel)) return;
  if (drop.group && (!rank || bonus.upgrade?.group !== drop.group || bonus.upgrade?.level !== drop.rank ||
      bonus.upgrade.seasonId !== 37 || bonus.upgrade.itemLevel !== rank.itemLevel)) return;
  return { contextId: drop.contextId, bonusIds: [id, ...(activity.group === "dungeon" && activity.difficulty === "heroic" ? [7244] : []), ...extras],
    expectedLevel: bonus.itemLevel.amount, item };
}

// Physical equipability alone admits e.g. intellect maces on Fury warriors.
// Reject known off-spec loot before the shortlist, retaining statless procs.
const primaries = {
  strength: [4, 71, 72, 74], agility: [3, 71, 72, 73], intellect: [5, 71, 73, 74],
};
export function farmPrimary(specId: number) {
  if ([66, 70, 71, 72, 73, 250, 251, 252].includes(specId)) return "strength";
  if ([103, 104, 253, 254, 255, 259, 260, 261, 263, 268, 269, 577, 581].includes(specId)) return "agility";
  return "intellect";
}
export function matchesFarmSpec(specId: number, item: { specs?: number[]; stats?: {id:number; alloc:number}[] }) {
  if (item.specs?.length && !item.specs.includes(specId)) return false;
  const primary = item.stats?.filter(stat => stat.alloc > 0 && [3,4,5,71,72,73,74].includes(stat.id)) ?? [];
  return !primary.length || primary.some(stat => primaries[farmPrimary(specId)].includes(stat.id));
}
