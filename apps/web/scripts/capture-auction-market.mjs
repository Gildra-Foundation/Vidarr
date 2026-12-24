// Capture public listings only. No account, profile, headers or URLs on disk.
import { fetchAuctionItemReference, parseAuctionItemReference } from "../lib/wow/auctionItemReference.ts";
import { hash } from "node:crypto";
import { mkdir, writeFile, mkdtemp } from "node:fs/promises";
import { join } from "node:path";
import { gzipSync } from "node:zlib";
import { pathToFileURL } from "node:url";
import { auctionApplicationToken } from "../lib/wow/auctionBrowserData.ts";
import { assertFreshMarket, parseAuctionSnapshotRows } from "../lib/wow/auctionMarket.ts";
import { parseAuctionListings } from "../lib/wow/auctionBrowser.ts";

export function endpoint(region, id) {
  if (!["eu", "us", "kr", "tw"].includes(region) || !(id === null || (Number.isSafeInteger(id) && id > 0)))
    throw Error("invalid_market_key");
  const path = id === null ? "auctions/commodities" : "connected-realm/" + id + "/auctions";
  return "https://" + region + ".api.blizzard.com/data/wow/" + path + "?namespace=dynamic-" + region;
}
export async function captureMarket(root, region, ids, request = fetch, authorize = auctionApplicationToken) {
  if (!ids.length || new Set(ids).size !== ids.length || ids.includes(null)) throw Error("invalid_realm_set");
  for (const id of ids) endpoint(region, id);
  const token = await authorize();
  await mkdir(root, { recursive: true, mode: 0o700 });
  const dir = await mkdtemp(join(root, region + "-"));
  const files = [];
  for (const id of [null, ...ids]) {
    const response = await request(endpoint(region, id), {
      headers: { Authorization: "Bearer " + token, Accept: "application/json" },
      redirect: "error",
      cache: "no-store",
      signal: AbortSignal.timeout(60000),
    });
    if (response.status !== 200 || !response.body) throw Error("market_status_" + response.status);
    const sourceUpdatedAt = response.headers.get("last-modified");
    assertFreshMarket({ sourceUpdatedAt: sourceUpdatedAt ?? "" });
    const chunks = [];
    let size = 0;
    for await (const chunk of response.body) {
      size += chunk.byteLength;
      if (size > 64 * 1024 * 1024) throw Error("market_too_large");
      chunks.push(chunk);
    }
    const payload = JSON.parse(Buffer.concat(chunks).toString("utf8"));
    if (id !== null) parseAuctionSnapshotRows(payload);
    else parseAuctionListings(payload, "commodities");
    const bytes = Buffer.from(JSON.stringify({ auctions: payload.auctions }));
    const file = (id ?? "commodities") + ".json.gz";
    await writeFile(join(dir, file), gzipSync(bytes), { mode: 0o600, flag: "wx" });
    files.push({
      id,
      sourceUpdatedAt: new Date(sourceUpdatedAt).toISOString(),
      capturedAt: new Date().toISOString(),
      rows: payload.auctions.length,
      sha256: hash("sha256", bytes),
    });
  }
  if (new Set(files.map((f) => f.sourceUpdatedAt)).size !== 1) throw Error("different_market_updates");
  const manifest = { version: 1, region, files };
  await writeFile(join(dir, "manifest.json"), JSON.stringify(manifest, null, 2) + "\n", {
    mode: 0o600,
    flag: "wx",
  });
  return { dir, manifest };
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const [root, region, ...ids] = process.argv.slice(2);
  try {
    if (process.env.VIDARR_GILDRA_DEV === "1") {
      const { connectDev } = await import("../../../local/gildra-dev.mjs");
      await connectDev();
    }
    const result = await captureMarket(root, region, ids.map(Number));
    if (process.env.GILDRA_REGION_REFERENCES === "1") {
      const refs = [];
      for (const id of [240948, 258911]) {
        const response = await fetchAuctionItemReference(
          region,
          id,
          "en_GB",
          await auctionApplicationToken(),
          new AbortController().signal,
        );
        if (!response.ok) throw Error("missing_reference");
        const ref = parseAuctionItemReference(await response.json(), id);
        if (!ref) throw Error("invalid_reference");
        refs.push(ref);
      }
      await writeFile(join(result.dir, "references.json"), JSON.stringify(refs), { flag: "wx", mode: 0o600 });
    }
    console.log(JSON.stringify(result));
  } catch (e) {
    console.error(e.message);
    process.exitCode = 1;
  }
  if (process.env.VIDARR_GILDRA_DEV === "1") process.exit(process.exitCode ?? 0);
}
