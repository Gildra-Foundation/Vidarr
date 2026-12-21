import "server-only";
import { getCatalogPage, getCatalogEntity, type CatalogRelationship } from "@/lib/api/client";
import { apiInternalUrl } from "@/lib/env";
import type { CatalogGearEntity } from "../gearCandidates";
import { sourcePool } from "./sourcePool";
export type FarmLoot = {
  tokenId?: number; tokenName?: string;
  entity: CatalogGearEntity;
  encounterId: number;
  encounterName: string;
  difficultyMask: unknown;
};
async function relationships(id: string, relation: string, signal: AbortSignal, locale = "en_US") {
  const all: CatalogRelationship[] = [];
  let cursor = "";
  for (let page = 0; page < 5; page++) {
    signal.throwIfAborted();
    const query = new URLSearchParams({
      locale,
      direction: "incoming",
      relation,
      limit: "100",
      ...(cursor ? {
        cursor
      } : {})
    });
    const response = await fetch(`${apiInternalUrl()}/v1/game/entities/${encodeURIComponent(id)}/relationships?${query}`, {
      cache: "no-store",
      signal: AbortSignal.any([signal, AbortSignal.timeout(20000)])
    });
    if (!response.ok) throw new Error("farm_sources_unavailable");
    const result = (await response.json()) as {
      data: CatalogRelationship[];
      pagination: {
        hasMore: boolean;
        nextCursor?: string;
      };
    };
    if (!Array.isArray(result.data)) throw new Error("invalid_farm_sources");
    all.push(...result.data);
    if (!result.pagination.hasMore) return all;
    if (!result.pagination.nextCursor || result.pagination.nextCursor === cursor) throw new Error("invalid_catalog_cursor");
    cursor = result.pagination.nextCursor;
  }
  throw new Error("farm_source_limit_exceeded");
}
async function readLoot(name: string, locale: "ru" | "en", signal: AbortSignal) {
  const instances = await getCatalogPage({
    locale: "en_US",
    type: "instance",
    query: name,
    limit: 20,
    fresh: true
  });
  signal.throwIfAborted();
  const normalize = (s: string) => s.toLowerCase().replace(/[^a-z0-9]/g, "");
  const instance = instances.data.find(e => normalize(e.name) === normalize(name));
  if (!instance) return {
    instance: null,
    loot: [] as FarmLoot[]
  };
  const language=locale==="ru"?"ru_RU":"en_US";
  const [localized,links]=await Promise.all([
    locale==="ru"?getCatalogEntity(instance.id,language,"",true,signal):instance,
    relationships(instance.id,"belongs_to",signal,language)
  ]);
  const encounters=links.filter(row=>row.entity.type==="encounter");
  const sources: Array<{
    id: string;
    encounterId: number;
    encounterName: string;
    difficultyMask: unknown;
    buildId: number;
  }> = [];
  const drops:CatalogRelationship[][]=[];
  for(let offset=0;offset<encounters.length;offset+=4){
    drops.push(...await Promise.all(encounters.slice(offset,offset+4).map(encounter=>
      relationships(encounter.entity.id,"obtained_from",signal,language))));
  }
  for (const [index,encounter] of encounters.entries()) {
    for (const row of drops[index]) {
      if (row.entity.type !== "item" || row.attributes?.source_type !== "encounter" || row.attributes?.source_id !== encounter.entity.externalId || row.buildId !== encounter.buildId) continue;
      sources.push({
        id: row.entity.id,
        encounterId: encounter.entity.externalId,
        encounterName: encounter.entity.name,
        difficultyMask: row.attributes?.difficulty_mask,
        buildId: row.buildId
      });
    }
  }
  // A published relationship is the acquisition proof. Do not infer source
  // from a similarly named item or an ATT creature association.
  const ids = [...new Set(sources.map(s => s.id))];
  if (ids.length > 120) throw new Error("farm_source_limit_exceeded");
  const entities = new Map<string,CatalogGearEntity>();
  let cursor=0;
  await Promise.all(Array.from({length:Math.min(4,ids.length)},async()=>{
    while(cursor<ids.length){
      signal.throwIfAborted();
      const entity=await getCatalogEntity(ids[cursor++],language,"",true,signal);
      if(entity)entities.set(entity.id,entity as CatalogGearEntity);
    }
  }));
  return {
    complete: Boolean(localized)&&sources.length>0&&sources.every(s=>entities.get(s.id)?.buildId===s.buildId),
    instance: localized ?? instance,
    loot: sources.flatMap(s => {
      const entity = entities.get(s.id);
      return entity && entity.buildId === s.buildId ? [{
        entity,
        encounterId: s.encounterId,
        encounterName: s.encounterName,
        difficultyMask: s.difficultyMask
      }] : [];
    })
  };
}

const publicLoot=sourcePool(async(key,signal)=>{
  const [,locale,name]=JSON.parse(key);
  return readLoot(name,locale,signal);
},result=>Boolean(result.complete));

export function getFarmLoot(rule:{name:string},locale:"ru"|"en",signal:AbortSignal){
  return publicLoot(JSON.stringify([apiInternalUrl(),locale,rule.name]),signal);
}
