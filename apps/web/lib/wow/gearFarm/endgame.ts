import type { RewardBonusTreeNode } from "./rewardGeneration";

type Row = Record<string, number | string>;
// Drop ranks are documented independently of the stat/ilvl resolver. This
// is a Season 2 end-of-run schedule, never an upgrade or Great Vault schedule.
export const endgameRewardSources = [
  "https://news.blizzard.com/en-us/article/24294369/midnight-season-2-is-now-live",
  "https://www.icy-veins.com/wow/midnight-mythic-season-2-guide",
  "https://www.method.gg/guides/gear-item-level-from-raid-bosses-and-mythic-dungeons-in-wow-midnight-season-2",
];
const raidRanks: Readonly<Record<number, number>> = { 2888: 1, 2874: 2, 2894: 2, 2882: 3, 2871: 3, 2887: 3, 2883: 4, 2895: 4 };
export function endgameGroupBonus(input: {
  node: RewardBonusTreeNode; contextId: number; keyLevel?: number;
  encounterId: number; rootTreeIds: number[]; entries: Row[];
}): number | null {
  const { node, contextId, keyLevel } = input;
  let rank: number | undefined;
  if (contextId === 16) {
    if (!Number.isSafeInteger(keyLevel) || Number(keyLevel) < 2 || Number(keyLevel) > 10) return null;
    const low = Number(keyLevel) <= 5;
    if (node.ChildItemBonusListGroupID !== (low ? 616 : 617) || node.IblGroupPointsModSetID !== (low ? 4426 : 4427)) return null;
    rank = low ? (Number(keyLevel) <= 3 ? 2 : Number(keyLevel) === 4 ? 3 : 4) : Number(keyLevel) <= 7 ? 1 : Number(keyLevel) <= 9 ? 2 : 3;
  } else {
    const groups: Record<number, number> = { 4: 615, 3: 616, 5: 617, 6: 618 };
    // Ordinary boss drops only. Rare, special/conditional and tier-token trees
    // need their own acquisition proof and must not inherit ordinary ranks.
    const root = input.rootTreeIds[0];
    const finalBoss = input.encounterId === 2883 || input.encounterId === 2895;
    if (input.rootTreeIds.length !== 1 || !(root === 5996 || root === 6108 && finalBoss && contextId !== 6) ||
      node.ChildItemBonusListGroupID !== groups[contextId] || node.IblGroupPointsModSetID !== 4366) return null;
    rank = raidRanks[input.encounterId];
  }
  if (!rank) return null;
  const matches = input.entries.filter(row => row.ItemBonusListGroupID === node.ChildItemBonusListGroupID && row.SequenceValue === rank);
  if (matches.length !== 1) return null;
  const row = matches[0];
  return [0, 2].includes(Number(row.Flags)) && row.PlayerConditionID === 0 && row.ItemLevelSelectorID === 0 && Number(row.ItemBonusListID) > 0 ? Number(row.ItemBonusListID) : null;
}

/** Bound the native work fairly: normal dungeons cannot consume the entire
 * budget before a raid or Mythic+ gets its first exact reward comparison. */
export function fairFarmProbes<T extends { activity: { id: string } }>(rows: T[], limit: number): T[] {
  const groups = new Map<string, T[]>();
  for (const row of rows) { const group = groups.get(row.activity.id) ?? []; group.push(row); groups.set(row.activity.id, group); }
  const result: T[] = [];
  for (let index = 0; result.length < Math.min(limit, rows.length); index++) {
    for (const group of groups.values()) { if (group[index]) result.push(group[index]); if (result.length === limit) break; }
  }
  return result;
}
