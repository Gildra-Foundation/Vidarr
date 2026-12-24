// Offline only. Compare a saved recommendation with raw realm and regional
// responses. Never log the player's profile, item names or request headers.
import { readFileSync } from "node:fs";
import { hash } from "node:crypto";
import { gunzipSync } from "node:zlib";
import { pathToFileURL } from "node:url";
import { parseAuctionSnapshotRows } from "../lib/wow/auctionMarket.ts";
import { parseAuctionListings } from "../lib/wow/auctionBrowser.ts";
import { summarizeAuctions } from "../lib/wow/auctionMarketSummary.ts";
import { auctionVariantKey } from "../lib/wow/auctionItemVariant.ts";
import { buildAuctionShoppingRows } from "../lib/wow/auctionShoppingList.ts";
import { checkAuctionShoppingRows, shoppingBudget, validShoppingReceipt } from "../lib/wow/auctionShoppingCheck.ts";

function readLots(realm, lots) {
  const { offers, intake } = parseAuctionSnapshotRows(realm);
  const selected = offers.filter(o => lots.has(o.auctionId)).map(o => ({ ...o, variantKey: auctionVariantKey(o) }));
  return { selected, intake };
}

export function replayReceipt(receipt, realm, regional) {
  return verify(receipt, () => realm, () => regional);
}

// Batch callers already parsed this immutable snapshot. Reuse its lot index
// and exact regional ladders. Never reuse this closure across refreshes.
export function receiptChecker(offers, prices) {
  const index = new Map(offers.map(offer => [offer.auctionId, offer]));
  return ({ result, budgetCopper }) => {
    if (!validShoppingReceipt(result, budgetCopper)) throw new Error("invalid_receipt");
    const rows = buildAuctionShoppingRows(result.purchases, result.enhancement?.configuration.consumables);
    const selected = rows.filter(r => r.kind === "item").map(r => index.get(r.auctionId))
      .filter(Boolean).map(o => ({ ...o, variantKey: auctionVariantKey(o) }));
    return checkRows(result, budgetCopper, rows, selected, prices);
  };
}

function verify({ result, budgetCopper }, loadRealm, loadRegional) {
  if (!validShoppingReceipt(result, budgetCopper)) throw new Error("invalid_receipt");
  const rows = buildAuctionShoppingRows(result.purchases, result.enhancement?.configuration.consumables);
  const lots = new Set(rows.filter(r => r.kind === "item").map(r => r.auctionId));
  const goods = new Set(rows.filter(r => r.kind !== "item").map(r => r.itemId));
  // Release raw realm data before inflating the regional snapshot.
  const { selected, intake } = readLots(loadRealm(), lots);
  const commodities = parseAuctionListings(loadRegional(), "commodities");
  const prices = Object.fromEntries(summarizeAuctions(commodities.filter(r => goods.has(r.itemId))));
  return { intake, regionalRows: commodities.length, ...checkRows(result, budgetCopper, rows, selected, prices) };
}

function checkRows(result, budgetCopper, rows, selected, prices) {
  const checked = checkAuctionShoppingRows(rows, [], selected, prices);
  const budget = shoppingBudget(checked, budgetCopper, result.totalCopper !== null);
  return {
    ...budget,
    exact: budget.budgetStatus === "within" && result.totalCopper === budget.remainingCopper &&
      checked.every(r => r.status === "available"),
    rows: checked.map(({ key, status, quotedCopper, currentCopper }) => ({ key, status, quotedCopper, currentCopper })),
  };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const paths = process.argv.slice(2);
  if (paths.length !== 3) throw new Error("Expected receipt.json realm.json commodities.json (optionally gzipped)");
  const start = performance.now();
  const sha256 = [];
  let loadMs = 0;
  function load(path) {
    const before = performance.now();
    const file = readFileSync(path);
    const bytes = path.endsWith(".gz") ? gunzipSync(file) : file;
    sha256.push(hash("sha256", bytes));
    const data = JSON.parse(bytes.toString("utf8"));
    loadMs += performance.now() - before;
    return data;
  }
  const report = verify(load(paths[0]), () => load(paths[1]), () => load(paths[2]));
  console.log(JSON.stringify({ sha256, node: process.version, ...report, loadMs,
    checkMs: performance.now() - start - loadMs, peakRssKiB: process.resourceUsage().maxRSS }, null, 2));
  if (!report.exact) process.exitCode = 2;
}
