import {boundedMap} from "./gear/boundedMap";
import "server-only";
import { contentManifest } from "@gildra/game-data";
import { getCatalogEntity, getCatalogPage, type CatalogRecord } from "@/lib/api/client";
import { apiInternalUrl } from "@/lib/env";
import { buildGearCandidatePool, gearCandidateCatalogQuery, type CatalogGearEntity, type GearCandidateContext } from "./gearCandidates";

type ManifestEntry = { season?: string | null; status?: string; activity?: string; names?: { en?: string | null; ru?: string | null }; build?: string | null };

// Auction-only public catalog facts. Prices, ownership, native variants and
// eligibility decisions are never cached here. Positive catalog facts survive
// a full calculation; missing facts still follow discovery's short repair retry.
const auctionFactLifetime = 5 * 60_000;
const missingAuctionFactLifetime = 60_000;
type Fact<T> = { value: T | null; expiresAt: number };
const auctionRecords = new Map<string, Fact<CatalogRecord>>();
const auctionEntities = new Map<string, Fact<NonNullable<Awaited<ReturnType<typeof getCatalogEntity>>>>>();
function cachedFact<T>(cache: Map<string, Fact<T>>, key: string): T | null | undefined {
  const entry = cache.get(key);
  if (!entry) return undefined;
  cache.delete(key);
  if (entry.expiresAt <= Date.now()) return undefined;
  cache.set(key, entry);
  return structuredClone(entry.value);
}
function rememberFact<T>(cache: Map<string, Fact<T>>, key: string, value: T | null, capacity: number) {
  cache.delete(key);
  cache.set(key, { value: structuredClone(value), expiresAt: Date.now() + (value === null ? missingAuctionFactLifetime : auctionFactLifetime) });
  while (cache.size > capacity) cache.delete(cache.keys().next().value!);
}
async function catalogDetail(id: string, locale: "en_US" | "ru_RU", signal: AbortSignal | undefined, auctionCache: boolean) {
  signal?.throwIfAborted();
  const key = `${apiInternalUrl()}|${locale}|${id}`;
  const hit = auctionCache ? cachedFact(auctionEntities, key) : undefined;
  if (hit !== undefined) return hit;
  const entity = await getCatalogEntity(id, locale, "", true, signal);
  signal?.throwIfAborted();
  // Bound both the number and size of reusable public details. Large
  // payloads still reach the caller, but cannot evict a whole realm.
  if (auctionCache && JSON.stringify(entity).length <= 16_384) rememberFact(auctionEntities, key, entity, 8192);
  return entity;
}

// At most one speculative group per process. No discovery cursor is
// touched here. A failed prefetch falls back to the ordinary verified read.
let warming = false;
export function prefetchAuctionDetails(records: readonly CatalogRecord[], locale: "en_US" | "ru_RU", signal: AbortSignal) {
  if (warming || signal.aborted || !records.length) return;
  const controller = new AbortController();
  const stop = AbortSignal.any([signal, controller.signal]);
  const pending = records.slice(0, 512);
  warming = true;
  void gearEntityDetails(pending, locale, false, stop, true)
    .catch(() => undefined).finally(() => { warming = false; });
  return () => controller.abort();
}

export function currentGearSeason() {
  const manifest = contentManifest as unknown as { editions: Array<ManifestEntry & { id?: string; patch?: string; sourceUrl?: string; verificationStatus?: string }>; instances: ManifestEntry[] };
  const retail = manifest.editions.find((entry) => entry.id === "wow:edition:retail" && entry.status === "live");
  if (!retail?.season || !retail.patch || !retail.sourceUrl || retail.verificationStatus !== "official") throw new Error("current_season_unverified");
  const activities = manifest.instances.filter((entry) => entry.season === retail.season && entry.status === "live");
  return {
    id: retail.season, patch: retail.patch, expansionId: 11, build: activities.find((entry) => entry.build)?.build ?? undefined,
    sourceUrl: retail.sourceUrl,
    activityNames: activities.flatMap((entry) => [entry.names?.en, entry.names?.ru].filter((value): value is string => Boolean(value))),
  };
}

export async function gearEntityDetails(records: CatalogRecord[], locale: "en_US" | "ru_RU", includeSources = true, signal?: AbortSignal, auctionCache = false) {
  signal?.throwIfAborted();
  // A rolling window avoids a barrier on the slowest request in each
  // group of eight. Keep catalog order independent of network timing.
  const output = new Array<CatalogGearEntity | undefined>(records.length);
  let cursor = 0;
  await Promise.all(Array.from({ length: Math.min(8, records.length) }, async () => {
    while (cursor < records.length) {
      signal?.throwIfAborted();
      const index = cursor++, record = records[index];
      const localized = await catalogDetail(record.id, locale, signal, auctionCache);
      signal?.throwIfAborted();
      if (!localized) continue;
      const english = !includeSources || locale === "en_US" ? localized : await catalogDetail(record.id, "en_US", signal, auctionCache);
      const localizedBlocks = localized.tooltip?.blocks ?? [];
      const englishAcquisition = english?.tooltip?.blocks?.filter((entry) => entry.type === "acquisition") ?? [];
      output[index] = { ...localized, tooltip: { ...localized.tooltip, blocks: [...localizedBlocks.filter((entry) => entry.type !== "acquisition"), ...englishAcquisition] } } as CatalogGearEntity;
    }
  })).catch(error => { cursor = records.length; throw error; });
  return output.filter((entity): entity is CatalogGearEntity => Boolean(entity));
}

export async function getGearCandidatesForEquippedItem(input: {
  itemId: number; itemName: string; itemLevel: number; slotType: string; classId: number; specId: number; characterLevel: number; raceId?: number; faction?: string; locale?: "en" | "ru";
}) {
  const locale = input.locale === "en" ? "en_US" : "ru_RU";
  const context: GearCandidateContext = {
    classId: input.classId, specId: input.specId, characterLevel: input.characterLevel, raceId: input.raceId, faction: input.faction, slotType: input.slotType,
    currentItemLevel: input.itemLevel, anchorItemClassId: -1, anchorItemSubclassId: -1,
    season: currentGearSeason(),
  };
  const records: CatalogRecord[] = [];
  let cursor: string | undefined;
  for (let pageIndex = 0; pageIndex < 5; pageIndex++) {
    const page = await getCatalogPage({ ...gearCandidateCatalogQuery(input.slotType, input.itemLevel), locale, cursor });
    records.push(...page.data);
    if (!page.pagination.hasMore) break;
    cursor = page.pagination.nextCursor;
    if (!cursor) throw new Error("invalid_catalog_cursor");
  }
  const pool = buildGearCandidatePool(await gearEntityDetails(records, locale), context);
  return { ...pool, context, anchor: { itemId: input.itemId, name: input.itemName, itemLevel: input.itemLevel }, catalogCount: records.length };

}

/** cachedOnly reads detached unexpired facts without HTTP or renewing their TTL. */
export async function lookupGearRecords(ids: number[], locale: "en_US" | "ru_RU", classId?: number, maxRequiredLevel?: number, signal?: AbortSignal, auctionCache = false,
  { cachedOnly = false }: { cachedOnly?: boolean } = {}) {
  signal?.throwIfAborted();
  const unique = [...new Set(ids)];
  if (cachedOnly && !auctionCache) throw new Error("auction_cache_required");
  if (auctionCache) {
    const prefix = `${apiInternalUrl()}|${locale}|${classId ?? ""}|${maxRequiredLevel ?? ""}|`;
    const known = new Map<number, CatalogRecord | null>();
    const missing = unique.filter(id => {
      const hit = cachedFact(auctionRecords, prefix + id);
      if (hit === undefined) return true;
      known.set(id, hit); return false;
    });
    if (missing.length && !cachedOnly) {
      const loaded = await readCatalogPages(missing, locale, classId, maxRequiredLevel, signal, 8);
      signal?.throwIfAborted();
      const found = new Map(loaded.map(record => [record.externalId, record]));
      for (const id of missing) {
        const value = found.get(id) ?? null;
        rememberFact(auctionRecords, prefix + id, value, 12_000); known.set(id, value);
      }
    }
    return unique.flatMap(id => known.get(id) ? [known.get(id)!] : []);
  }
  return readCatalogPages(unique,locale,classId,maxRequiredLevel,signal,4);
}

async function readCatalogPages(ids:number[], locale:"en_US"|"ru_RU",itemClassId:number|undefined,
  maxRequiredLevel:number|undefined,signal:AbortSignal|undefined,width:number){
  const groups=Array.from({length:Math.ceil(ids.length/100)},(_,i)=>ids.slice(i*100,i*100+100));
  const pages=await boundedMap(groups,width,signal,externalIds=>getCatalogPage({
    externalIds,locale,type:"item",limit:100,includeTotal:false,itemClassId,maxRequiredLevel,fresh:true,signal
  }));
  return pages.flatMap(page=>page.data);
}
export async function lookupGearEntities(ids: number[], locale: "en_US" | "ru_RU", signal?: AbortSignal,
  { includeSources = true, auctionCache = false }: { includeSources?: boolean; auctionCache?: boolean } = {}) {
  return gearEntityDetails(await lookupGearRecords(ids, locale, undefined, undefined, signal, auctionCache), locale, includeSources, signal, auctionCache);
}
