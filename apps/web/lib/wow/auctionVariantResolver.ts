import "server-only";
import { awaitWorkerAdmission } from "./workerAdmission";
import {roleBuild,roleBuildHeader,roleEngine} from "./gearFarm/roleEngine";
import { auctionVariantChange, auctionVariantKey, type ResolvedAuctionVariant } from "./auctionItemVariant";
import type { AuctionOffer } from "./auctionMarket";
type VariantResolutionInput = {
  offers: Array<{
    offer: AuctionOffer;
    slot: string;
  }>;
  batchLimit?: 16 | 64;
  /** Only supplied after this search has verified its current worker. */
  expectedEngine?: string;
  farmBuild?: typeof roleBuild;
  parallelBatches?: boolean;
  spec: string;
  characterLevel: number;
  signal: AbortSignal;
  onProgress?: (completed: number, total: number) => void;
};

// Keep small metadata lookups in one process and balance larger waves over two workers.
const parallelPageThreshold = 24;

// Public item facts only. A price change does not alter an item. Slot,
// bonus/modifier changes and native build changes require new measurements.
const facts = new Map<string, { expires: number; item: ResolvedAuctionVariant }>();
export async function resolveAuctionVariants(input: VariantResolutionInput) {
  input.signal.throwIfAborted();
  const engine = input.expectedEngine;
  if(input.farmBuild&&engine&&engine!==roleEngine)throw new Error("simulation_version_changed");
  if (!engine || !input.offers.length || input.onProgress) return resolveUncached(input);
  const prefix = JSON.stringify([process.env.ROTATION_WORKER_URL, input.farmBuild, engine, input.spec, input.characterLevel]);
  const unique = new Map(input.offers.map(row => [auctionVariantKey(row.offer), row]));
  const hits = new Map<string, ResolvedAuctionVariant>();
  const missing: typeof input.offers = [];
  for (const [key, row] of unique) {
    const id = prefix + JSON.stringify([row.slot, key]);
    const hit = facts.get(id);
    if (!hit || hit.expires <= Date.now()) {
      if (hit) facts.delete(id);
      missing.push(row);
    } else hits.set(key, structuredClone(hit.item));
  }
  if (!missing.length) return { engine, batchLimit: input.batchLimit ?? 16, variants: hits };
  const result = await resolveUncached({ ...input, offers: missing });
  input.signal.throwIfAborted();
  // A page of unsupported variants can have no native measurements.
  if (!result.engine && [...result.variants.values()].every(item => item.error)) {
    for (const [key, item] of hits) result.variants.set(key, item);
    return result;
  }
  if (result.engine !== engine) throw new Error("simulation_version_changed");
  for (const [key, item] of result.variants) {
    if (item.error || !item.itemLevel || !item.stats || JSON.stringify(item).length > 8192) continue;
    const id = prefix + JSON.stringify([unique.get(key)!.slot, key]);
    facts.set(id, { item: structuredClone(item), expires: Date.now() + 300_000 });
    if (facts.size > 8192) facts.delete(facts.keys().next().value!);
  }
  for (const [key, item] of hits) result.variants.set(key, item);
  return result;
}

async function resolveUncached(input: VariantResolutionInput) {
  const unique = [...new Map(input.offers.map(v => [auctionVariantKey(v.offer), v])).values()];
  if (!input.parallelBatches || input.batchLimit !== 64 || unique.length <= parallelPageThreshold) return resolveVariantPages(input, unique);
  // Each worker request owns its own response validation and legacy fallback.
  // Publish progress only after both pages agree on the native engine.
  const controller = new AbortController();
  const signal = AbortSignal.any([input.signal, controller.signal]);
  const variants = new Map<string, ResolvedAuctionVariant>();
  let engine = "";
  let batchLimit: 16 | 64 = 64;
  try {
    for (let offset = 0; offset < unique.length; offset += 128) {
      const wave = unique.slice(offset, offset + 128);
      const split = wave.length <= parallelPageThreshold ? wave.length : Math.ceil(wave.length / 2);
      const pages = [wave.slice(0, split), wave.slice(split)].filter(page => page.length);
      const requests = pages.map(page => resolveVariantPages({ ...input, signal, batchLimit, onProgress: undefined }, page));
      const results = await Promise.all(requests);
      for (const result of results) {
        if (engine && result.engine && engine !== result.engine) throw new Error("simulation_version_changed");
        engine ||= result.engine;
        if (result.batchLimit === 16) batchLimit = 16;
        for (const [key, item] of result.variants) variants.set(key, item);
      }
      input.onProgress?.(variants.size, unique.length);
    }
    return { engine, batchLimit, variants };
  } finally {
    controller.abort();
  }
}

async function resolveVariantPages(input: VariantResolutionInput, unique: VariantResolutionInput["offers"]) {
  const resolved = new Map<string, ResolvedAuctionVariant>();
  let engine = "";
  let batchLimit = input.batchLimit ?? 16;
  let advertisedLimit: 16 | 64 = 16;
  for (let offset = 0; offset < unique.length;) {
    input.signal.throwIfAborted();
    const variants = unique.slice(offset, offset + batchLimit).map(v => ({
      key: auctionVariantKey(v.offer),
      change: auctionVariantChange(v.offer, v.slot)
    }));
    const signal = AbortSignal.any([input.signal, AbortSignal.timeout(65000)]);
    const request = () => fetch(`${(process.env.ROTATION_WORKER_URL ?? "http://127.0.0.1:58082").replace(/\/$/, "")}/v1/wow/gear/variants`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(input.farmBuild?{[roleBuildHeader]:input.farmBuild}:{})
      },
      cache: "no-store",
      signal,
      body: JSON.stringify({
        spec: input.spec,
        characterLevel: input.characterLevel,
        variants
      })
    });
    // A dropped connection can leave this read-only lookup without a response.
    // Allow one connection retry across all admission attempts.
    let retriedConnection = false;
    const response = await awaitWorkerAdmission(() => request().catch((error: unknown) => {
      signal.throwIfAborted();
      if (retriedConnection || !(error instanceof TypeError) || error.message !== "fetch failed") throw error;
      retriedConnection = true;
      return request();
    }), signal);
    const payload = (await response.json()) as {
      engine?: string;
      variants?: ResolvedAuctionVariant[];
      code?: string;
    };
    if (variants.length > 16 && response.status === 400 && payload.code === "invalid_variant_request") {
      batchLimit = 16;
      continue;
    }
    if (!response.ok || response.headers.get("x-gildra-engine") !== "simulationcraft") throw new Error(payload.code === "variant_metadata_worker_upgrade_required" ? payload.code : "variant_resolution_unavailable");
    if (!Array.isArray(payload.variants) || payload.variants.length !== variants.length) throw new Error("invalid_variant_resolution");
    if(input.farmBuild&&(response.headers.get(roleBuildHeader)!==roleBuild||
        (payload.engine!==roleEngine && (payload.engine||payload.variants.some(row=>!row.error)))))
      throw new Error("simulation_version_changed");
    const expected = new Map(variants.map(v => [v.key, v.change.itemId]));
    const seen = new Set<string>();
    for (const item of payload.variants) {
      if (expected.get(item.key) !== item.itemId || seen.has(item.key)) throw new Error("invalid_variant_resolution");
      seen.add(item.key);
      resolved.set(item.key, item);
    }
    if (payload.engine) {
      if (!payload.engine.startsWith("SimulationCraft") || engine && engine !== payload.engine) throw new Error("simulation_version_changed");
      engine = payload.engine;
    }
    advertisedLimit = response.headers.get("x-gildra-variant-batch-limit") === "64" ? 64 : 16;
    batchLimit = Math.min(batchLimit, advertisedLimit) as 16 | 64;
    offset += variants.length;
    input.onProgress?.(offset, unique.length);
  }
  return {
    engine,
    batchLimit: advertisedLimit,
    variants: resolved
  };
}
