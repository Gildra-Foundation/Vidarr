import "server-only";
import { createHash, randomUUID } from "node:crypto";
import { mkdir, readFile, readdir, rename, stat, unlink, writeFile } from "node:fs/promises";
import { isAbsolute, join } from "node:path";
import { promisify } from "node:util";
import { gzip, gunzip } from "node:zlib";
import { assertFreshMarket } from "./auctionMarket";

export const checkInterval = 4 * 60_000;
const hotFor = 30 * 60_000;
type Watch = { until: number; due: number; refresh: () => Promise<unknown> };

export function createMarketWatch(now = Date.now) {
  const hot = new Map<string, Watch>();
  let running = false;
  function visit(key: string, refresh: Watch["refresh"], verified = now()) {
    const at = now();
    hot.delete(key);
    const group = key.split(":")[0] + ":";
    const peers = [...hot.keys()].filter(k => k.startsWith(group));
    if (peers.length >= 4) hot.delete(peers[0]);
    hot.set(key, { until: at + hotFor, due: verified + checkInterval, refresh });
  }
  async function tick() {
    if (running) return;
    const at = now();
    for (const [k,v] of hot) if (at >= v.until) hot.delete(k);
    const next = [...hot.values()].sort((a,b) => a.due-b.due)[0];
    if (!next || next.due > at) return;
    running = true;
    try {
      await next.refresh();
      next.due = now() + checkInterval;
    } catch {
      next.due = now() + 60_000;
    } finally { running = false; }
  }
  return { visit, tick, size: () => hot.size };
}

const globals = globalThis as typeof globalThis & {
  __publicMarketWatch?: ReturnType<typeof createMarketWatch>;
  __publicMarketTimer?: NodeJS.Timeout;
};
// Register only a public address and application-authenticated loader, never
// a request, character, user token or the large snapshot itself.
export function watchMarket(key: string, refresh: Watch["refresh"], verified: number) {
  if (process.env.VIDARR_GILDRA_DEV !== "1" && (!process.env.BATTLENET_CLIENT_ID || !process.env.BATTLENET_CLIENT_SECRET)) return;
  const watch = globals.__publicMarketWatch ??= createMarketWatch();
  watch.visit(key, refresh, verified);
  globals.__publicMarketTimer ??= setInterval(async () => {
    await watch.tick();
    if (!watch.size()) {
      clearInterval(globals.__publicMarketTimer);
      delete globals.__publicMarketTimer;
    }
  }, 5000).unref();
}

type PublicMarket = { sourceUpdatedAt: string | null; fetchedAt: string };
const compress = promisify(gzip), decompress = promisify(gunzip);
const limit = 96 * 1024 * 1024;
const hash = (s: string) => createHash("sha256").update(s).digest("hex");
function file(key: string) {
  const root = process.env.GILDRA_AUCTION_STATE_DIR;
  if (!root || !isAbsolute(root)) return;
  const dir = join(/* turbopackIgnore: true */ root,"public-markets");
  return { dir, path: join(dir,hash("v1:"+key)+".gz") };
}

export async function readPublicMarket<T extends PublicMarket>(key: string): Promise<T | undefined> {
  const f = file(key);
  if (!f) return;
  try {
    if ((await stat(/* turbopackIgnore: true */ f.path)).size > limit) return;
    const raw = await decompress(await readFile(/* turbopackIgnore: true */ f.path), { maxOutputLength: limit });
    const [scope,value] = JSON.parse(raw.toString("utf8")) as [string,T];
    if (scope !== key || !value.sourceUpdatedAt || !(Date.parse(value.fetchedAt) <= Date.now())) return;
    assertFreshMarket({ sourceUpdatedAt: value.sourceUpdatedAt });
    return value;
  } catch { return; }
}

export async function savePublicMarket<T extends PublicMarket>(key: string, value: T) {
  const f = file(key);
  if (!f || !value.sourceUpdatedAt) return;
  const tmp = f.path+"."+randomUUID();
  try {
    const data = Buffer.from(JSON.stringify([key,value]));
    if (data.length > limit) return;
    const bytes = await compress(data, { level: 1 });
    await mkdir(f.dir, { recursive: true, mode: 0o700 });
    await writeFile(tmp,bytes,{ flag:"wx",mode:0o600 });
    await rename(tmp,f.path);
    const names = (await readdir(/* turbopackIgnore: true */ f.dir)).filter(n => /^[a-f0-9]{64}\.gz$/.test(n));
    const all = await Promise.all(names.map(async n => {
      const path = join(f.dir,n);
      return { path, time: (await stat(/* turbopackIgnore: true */ path)).mtimeMs };
    }));
    for (const old of all.sort((a,b) => b.time-a.time).slice(12)) await unlink(old.path);
  } catch {
    // A public backup is optional. A failure cannot invalidate a live price.
    await unlink(tmp).catch(() => {});
  }
}
