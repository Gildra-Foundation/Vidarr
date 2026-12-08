import { lookupGearEntities } from "../gearCandidateRepository";
import type { FarmLoot } from "./repository";
import { getFarmSeason, type FarmSeason } from "./season";

export function tokenChildren(data: FarmSeason, tokenId: number, encounterId: number, classId: number) {
  const parent = data.items.get(tokenId);
  if (!parent?.sources?.some(s => s.instanceId === 1320 && s.encounterId === encounterId) ||
      parent.allowableClasses && !parent.allowableClasses.includes(classId)) return [];
  return (parent.contains ?? []).filter(id => {
    const child = data.items.get(id);
    return child?.itemSetId && child.itemClass === 4 && child.allowableClasses?.includes(classId);
  });
}

export async function expandRaidTokens(loot: FarmLoot[], classId: number, locale: string, signal: AbortSignal) {
  const data = await getFarmSeason(signal);
  const links = loot.flatMap(row => tokenChildren(data, row.entity.externalId, row.encounterId, classId).map(id => ({id, row})));
  if (!links.length) return { loot, incomplete: false };
  const entities = await lookupGearEntities([...new Set(links.map(l => l.id))], locale === "ru" ? "ru_RU" : "en_US");
  signal.throwIfAborted();
  const children = links.flatMap(({id, row}) => {
    const entity = entities.find(e => e.externalId === id);
    return entity ? [{ ...row, entity, tokenId: row.entity.externalId, tokenName: row.entity.name }] : [];
  });
  return { loot: [...loot, ...children], incomplete: children.length !== links.length };
}
