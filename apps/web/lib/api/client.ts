import { catalogSearchQuery } from "@/lib/platform/catalog/searchQuery";
import "server-only";
import { cookies } from "next/headers";
import { cache as perRequest } from "react";
import type { components } from "./schema";
import { apiInternalUrl } from "@/lib/env";

export type GameEntity = components["schemas"]["GameEntity"];
export type CatalogRecord = components["schemas"]["GameEntitySummary"] & {
  tooltip?: components["schemas"]["GameTooltip"];
};
export type CatalogRelationship = components["schemas"]["GameEntityRelationship"];
export type CatalogPage = {
  data: CatalogRecord[];
  pagination: { hasMore: boolean; nextCursor?: string; total?: number };
};

function apiURL() {
  return apiInternalUrl();
}

async function catalogFetchOptions(revalidate: number, tags: string[] = []) {
  const session = (await cookies()).get("gildra_admin_session")?.value;
  if (session) {
    return {
      cache: "no-store" as const,
      headers: { Cookie: `gildra_admin_session=${encodeURIComponent(session)}` },
    };
  }
  return { cache: "force-cache" as const, next: { revalidate, tags } };
}

type DevelopmentCatalogCacheEntry = { expiresAt: number; bytes: number; value: unknown };
type DevelopmentCatalogCacheState = { entries: Map<string, DevelopmentCatalogCacheEntry>; bytes: number };
type CatalogGlobal = typeof globalThis & { __gildraDevelopmentCatalogCache?: DevelopmentCatalogCacheState };
const catalogGlobal = globalThis as CatalogGlobal;
const developmentCatalogCache = catalogGlobal.__gildraDevelopmentCatalogCache ??= { entries: new Map(), bytes: 0 };
const developmentCatalogCacheMaxEntries = 32;
const developmentCatalogCacheMaxBytes = 4 * 1024 * 1024;

function readDevelopmentCatalogCache<T>(key: string): T | undefined {
  const entry = developmentCatalogCache.entries.get(key);
  if (!entry) return undefined;
  if (entry.expiresAt <= Date.now()) {
    developmentCatalogCache.entries.delete(key);
    developmentCatalogCache.bytes -= entry.bytes;
    return undefined;
  }
  // Refresh insertion order so the least recently used response is evicted first.
  developmentCatalogCache.entries.delete(key);
  developmentCatalogCache.entries.set(key, entry);
  return entry.value as T;
}

function writeDevelopmentCatalogCache(key: string, value: unknown, ttlSeconds: number) {
  if (ttlSeconds <= 0) return;
  const encoded = JSON.stringify(value);
  if (!encoded) return;
  const bytes = encoded.length * 2;
  if (bytes > developmentCatalogCacheMaxBytes) return;

  const previous = developmentCatalogCache.entries.get(key);
  if (previous) {
    developmentCatalogCache.entries.delete(key);
    developmentCatalogCache.bytes -= previous.bytes;
  }
  while (developmentCatalogCache.entries.size >= developmentCatalogCacheMaxEntries
    || developmentCatalogCache.bytes + bytes > developmentCatalogCacheMaxBytes) {
    const oldestKey = developmentCatalogCache.entries.keys().next().value as string | undefined;
    if (oldestKey === undefined) break;
    const oldest = developmentCatalogCache.entries.get(oldestKey);
    if (oldest) developmentCatalogCache.bytes -= oldest.bytes;
    developmentCatalogCache.entries.delete(oldestKey);
  }
  developmentCatalogCache.entries.set(key, { value, bytes, expiresAt: Date.now() + ttlSeconds * 1000 });
  developmentCatalogCache.bytes += bytes;
}

// Next skips its per-request fetch dedupe for any fetch that carries a signal,
// and every catalog fetch carries its timeout. Without a caller's signal the same
// read is therefore shared within the request here (generateMetadata + page).
const sharedCatalogRequest = perRequest((path: string, revalidate: number, cache: RequestCache, timeoutMs: number) =>
  requestCatalog<unknown>(path, revalidate, cache, timeoutMs));

function catalogRequest<T>(path: string, revalidate = 300, cache: RequestCache = "force-cache", timeoutMs = 15_000, signal?: AbortSignal): Promise<T> {
  if (signal) return requestCatalog<T>(path, revalidate, cache, timeoutMs, signal);
  return sharedCatalogRequest(path, revalidate, cache, timeoutMs) as Promise<T>;
}

async function requestCatalog<T>(path: string, revalidate: number, cache: RequestCache, timeoutMs: number, signal?: AbortSignal): Promise<T> {
  signal?.throwIfAborted();
  const cacheOptions = cache === "no-store"
    ? { cache: "no-store" as const }
    : await catalogFetchOptions(revalidate, ["catalog"]);
  const useDevelopmentCache = process.env.NODE_ENV === "development"
    && cache === "force-cache"
    && cacheOptions.cache === "force-cache"
    && path.startsWith("/v1/game/");
  const cacheKey = `${apiURL()}${path}`;
  if (useDevelopmentCache) {
    const cached = readDevelopmentCatalogCache<T>(cacheKey);
    if (cached !== undefined) return cached;
  }

  const response = await fetch(`${apiURL()}${path}`, {
    ...cacheOptions,
    signal: AbortSignal.any([...(signal ? [signal] : []), AbortSignal.timeout(timeoutMs)]),
  });
  if (!response.ok) {
    let message = `Catalog request failed (${response.status})`;
    try {
      const problem = await response.json() as { message?: string; detail?: string };
      message = problem.detail ?? problem.message ?? message;
    } catch {
      // Keep the status-based recovery message when the upstream body is not JSON.
    }
    throw new Error(message);
  }
  const value = await response.json() as T;
  if (useDevelopmentCache && response.status === 200
    && /(?:^|,)\s*public(?:\s|,|$)/i.test(response.headers.get("cache-control") ?? "")) {
    writeDevelopmentCatalogCache(cacheKey, value, Math.min(revalidate, 60));
  }
  return value;
}

export type CatalogPageParams = {
  externalIds?: number[];
  locale: "en_US" | "ru_RU";
  product?: string;
  dataset?: string;
  type?: string;
  query?: string;
  cursor?: string;
  category?: string;
  facets?: string[];
  minItemLevel?: number;
  maxItemLevel?: number;
  minRequiredLevel?: number;
  maxRequiredLevel?: number;
  limit?: number;
  includeTotal?: boolean;
  itemClassId?: number;
  fresh?: boolean;
  timeoutMs?: number;
  signal?: AbortSignal;
};

export async function getCatalogPage({
  externalIds,
  locale,
  product = "wow",
  dataset = "",
  type = "",
  query = "",
  cursor = "",
  category = "",
  facets = [],
  minItemLevel,
  maxItemLevel,
  minRequiredLevel,
  maxRequiredLevel,
  limit = 24,
  // Full counts can require scanning the localization catalog. Keep paged
  // reads fast by default; callers that display an exact total opt in.
  includeTotal = false,
  itemClassId,
  fresh = false,
  timeoutMs = 15_000,
  signal,
}: CatalogPageParams): Promise<CatalogPage> {
  // Typed text goes to the catalog without quotes and punctuation (lib/platform/catalog/searchQuery.ts);
  // text with nothing to match (one letter, punctuation only) is an empty list, not a request.
  const search = catalogSearchQuery(query);
  if (query.trim() && !search) return { data: [], pagination: { hasMore: false, total: 0 } };
  const params = new URLSearchParams({ product, locale, limit: String(limit), includeTotal: String(includeTotal) });
  if (externalIds?.length) params.set("externalIds", externalIds.join(","));
  if (dataset) params.set("dataset", dataset);
  if (type) params.set("type", type);
  if (search) params.set("q", search);
  if (cursor) params.set("cursor", cursor);
  if (category) params.set("category", category);
  for (const facet of facets) {
    if (facet) params.append("facet", facet);
  }
  if (minItemLevel !== undefined) params.set("minItemLevel", String(minItemLevel));
  if (maxItemLevel !== undefined) params.set("maxItemLevel", String(maxItemLevel));
  if (minRequiredLevel !== undefined) params.set("minRequiredLevel", String(minRequiredLevel));
  if (maxRequiredLevel !== undefined) params.set("maxRequiredLevel", String(maxRequiredLevel));
  if (itemClassId !== undefined) params.set("itemClassId", String(itemClassId));
  const page = await catalogRequest<components["schemas"]["GameEntitySummaryPage"]>(`/v1/game/entity-summaries?${params}`, fresh ? 0 : 300, fresh ? "no-store" : "force-cache", timeoutMs, signal);
  return { data: page.data, pagination: page.pagination };
}

export function getCatalogEntity(id: string, locale: "en_US" | "ru_RU", dataset = "", fresh = false, signal?: AbortSignal): Promise<GameEntity | null> {
  return signal ? requestCatalogEntity(id, locale, dataset, fresh, signal) : sharedCatalogEntity(id, locale, dataset, fresh);
}

const sharedCatalogEntity = perRequest((id: string, locale: "en_US" | "ru_RU", dataset: string, fresh: boolean) =>
  requestCatalogEntity(id, locale, dataset, fresh));

async function requestCatalogEntity(id: string, locale: "en_US" | "ru_RU", dataset: string, fresh: boolean, signal?: AbortSignal): Promise<GameEntity | null> {
  signal?.throwIfAborted();
  const params = new URLSearchParams({ locale });
  if (dataset) params.set("dataset", dataset);
  const response = await fetch(
    `${apiURL()}/v1/game/entities/${encodeURIComponent(id)}?${params}`,
    {
      ...(fresh ? { cache: "no-store" as const } : await catalogFetchOptions(300, [`catalog-entity-${id}`])),
      signal: AbortSignal.any([...(signal ? [signal] : []), AbortSignal.timeout(15_000)]),
    },
  );
  if (response.status === 404) return null;
  if (!response.ok) throw new Error(`Catalog entity request failed (${response.status})`);
  return await response.json() as GameEntity;
}

