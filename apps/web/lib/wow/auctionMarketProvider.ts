import "server-only";
import { createHash } from "node:crypto";
import { assertFreshMarket, parseAuctionSnapshotRows, type AuctionSnapshot } from "./auctionMarket";
import type { BattleNetCharacter } from "./battleNetCharacters";
import { checkInterval, readPublicMarket, savePublicMarket, watchMarket } from "./auctionMarketCache";
import { auctionApplicationToken } from "./auctionBrowserData";
import { prepareGearMarket } from "./auctionGearCore";

type Entry = {
  mustRefresh?: boolean;
  value?: AuctionSnapshot;
  checkedAt: number;
  pending?: Promise<AuctionSnapshot>;
};
const globalState = globalThis as typeof globalThis & {
  __gildraAuctionMarkets?: Map<string, Entry>;
};
const markets = globalState.__gildraAuctionMarkets ??= new Map<string, Entry>();
/** The upstream request is shared; cancelling one waiter must not cancel others. */
function awaitMarket(pending: Promise<AuctionSnapshot>, signal?: AbortSignal) {
  if (!signal) return pending;
  return new Promise<AuctionSnapshot>((resolve, reject) => {
    const cleanup = () => signal.removeEventListener("abort", aborted);
    const aborted = () => { cleanup(); reject(signal.reason); };
    signal.addEventListener("abort", aborted, { once: true });
    // Both handlers remain attached after cancellation, so an abandoned shared
    // request cannot produce an unhandled rejection when its timeout expires.
    pending.then(value => { cleanup(); resolve(value); }, error => { cleanup(); reject(error); });
    if (signal.aborted) aborted();
  });
}
async function readJSON(response: Response) {
  if (!response.ok) throw new Error(response.status === 429 ? "market_rate_limited" : "market_unavailable");
  const reader = response.body?.getReader();
  if (!reader) throw new Error("invalid_market_response");
  const chunks: Uint8Array[] = [];
  let size = 0;
  for (;;) {
    const {
      value,
      done
    } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > 64 * 1024 * 1024) {
      await reader.cancel();
      throw new Error("market_response_too_large");
    }
    chunks.push(value);
  }
  return JSON.parse(Buffer.concat(chunks).toString("utf8")) as unknown;
}
export async function getCharacterAuctionMarket(character: BattleNetCharacter, accessToken: string, options: { refresh?: boolean; signal?: AbortSignal } = {}) {
  options.signal?.throwIfAborted();
  if (!["eu", "us", "kr", "tw"].includes(character.region)) throw new Error("market_region_unsupported");
  const root = `https://${character.region}.api.blizzard.com`;
  const namespace = `dynamic-${character.region}`;
  const headers = {
    Authorization: `Bearer ${accessToken}`,
    Accept: "application/json"
  };
  const realmResponse = await fetch(`${root}/data/wow/realm/${encodeURIComponent(character.realm.slug)}?namespace=${namespace}`, {
    headers,
    cache: "no-store",
    signal: options.signal ? AbortSignal.any([options.signal, AbortSignal.timeout(15000)]) : AbortSignal.timeout(15000)
  });
  const realm = (await readJSON(realmResponse)) as {
    connected_realm?: {
      href?: string;
    };
  };
  const href = realm.connected_realm?.href;
  options.signal?.throwIfAborted();
  if (!href) throw new Error("connected_realm_unresolved");
  const connected = new URL(href);
  const match = connected.pathname.match(/^\/data\/wow\/connected-realm\/(\d+)$/);
  if (connected.origin !== root || !match) throw new Error("connected_realm_unresolved");
  const connectedRealmId = Number(match[1]);
  if (!Number.isSafeInteger(connectedRealmId) || connectedRealmId <= 0) throw new Error("connected_realm_unresolved");
  const region = character.region;
  const snapshot = await awaitMarket(publicMarket(region, connectedRealmId, accessToken, options.refresh), options.signal);
  observeRealm(region, connectedRealmId, Date.parse(snapshot.fetchedAt));
  return snapshot;
}

function observeRealm(region: string, id: number, checked: number) {
  watchMarket(`gear:${region}:${id}`, async () => publicMarket(region,id,await auctionApplicationToken(),true), checked);
}

function prepare(value: AuctionSnapshot) {
  if (!value.byAuctionId) {
    if (process.env.GILDRA_GEAR_WASM) prepareGearMarket(value.offers);
    Object.defineProperty(value,"byAuctionId",{ value: new Map(value.offers.map(row => [row.auctionId,row])) });
  }
  return value;
}

function snapshotId(key: string, value: Pick<AuctionSnapshot,"sourceUpdatedAt" | "offers" | "intake">) {
  return createHash("sha256").update(JSON.stringify([key,value.sourceUpdatedAt,value.offers,value.intake])).digest("hex");
}

async function publicMarket(region: string, connectedRealmId: number, accessToken: string, refresh = false) {
  const key = `${region}:${connectedRealmId}`, diskKey = "gear:"+key;
  const existing = markets.get(key);
  if (existing?.pending) {
    if (refresh) existing.mustRefresh = true;
    return existing.pending;
  }
  if (!refresh && existing?.value && Date.now()-existing.checkedAt < checkInterval) {
    try {
      assertFreshMarket(existing.value);
      return existing.value;
    } catch { /* Revalidate when the source expires before our next poll. */ }
  }
  if (!existing && markets.size >= 4) {
    const victim = [...markets].find(([,e]) => !e.pending);
    if (!victim) throw new Error("market_busy");
    markets.delete(victim[0]);
  }
  const entry: Entry = existing ?? { checkedAt: 0 };
  entry.mustRefresh = refresh;
  const pending = (async () => {
    if (!entry.value) {
      const saved = await readPublicMarket<AuctionSnapshot>(diskKey);
      if (saved && saved.region === region && saved.connectedRealmId === connectedRealmId &&
          Array.isArray(saved.offers) && saved.id === snapshotId(key,saved)) {
        entry.value = prepare(saved);
        entry.checkedAt = Date.parse(saved.fetchedAt);
        if (!entry.mustRefresh && Date.now()-entry.checkedAt < checkInterval) return entry.value;
      }
    }
    const prior = entry.value;
    const response = await fetch(`https://${region}.api.blizzard.com/data/wow/connected-realm/${connectedRealmId}/auctions?namespace=dynamic-${region}`, {
      headers: { Authorization: `Bearer ${accessToken}`, Accept: "application/json",
        ...(prior ? {"If-Modified-Since": prior.sourceUpdatedAt} : {}) },
      cache: "no-store", redirect: "error", signal: AbortSignal.timeout(30000)
    });
    let value: AuctionSnapshot;
    if (response.status === 304 && prior) {
      assertFreshMarket(prior);
      value = { ...prior, fetchedAt: new Date().toISOString() };
      Object.defineProperty(value,"byAuctionId",{value:prior.byAuctionId});
    } else {
      const payload = await readJSON(response);
      const sourceUpdatedAt = response.headers.get("last-modified") ?? "";
      assertFreshMarket({ sourceUpdatedAt });
      const {offers,intake} = parseAuctionSnapshotRows(payload);
      const id = snapshotId(key,{sourceUpdatedAt,offers,intake});
      if (prior?.id === id) {
        value = { ...prior, fetchedAt: new Date().toISOString() };
        Object.defineProperty(value,"byAuctionId",{value:prior.byAuctionId});
      } else {
        value = prepare({id,region,connectedRealmId,sourceUpdatedAt,fetchedAt:new Date().toISOString(),offers,intake});
        await savePublicMarket(diskKey,value);
      }
    }
    entry.value = value;
    entry.checkedAt = Date.parse(value.fetchedAt);
    return value;
  })();
  entry.pending = pending;
  markets.set(key,entry);
  const settled = () => { if (entry.pending === pending) delete entry.pending; };
  void pending.then(settled, settled);
  return pending;
}
