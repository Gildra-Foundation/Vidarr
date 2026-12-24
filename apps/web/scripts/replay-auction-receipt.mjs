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

export function replayReceipt({ result, budgetCopper }, realm, regional) {
  if (!validShoppingReceipt(result, budgetCopper)) throw new Error("invalid_receipt");
  const rows = buildAuctionShoppingRows(result.purchases, result.enhancement?.configuration.consumables);
  const lots = new Set(rows.filter(r => r.kind === "item").map(r => r.auctionId));
  const goods = new Set(rows.filter(r => r.kind !== "item").map(r => r.itemId));
  const { offers, intake } = parseAuctionSnapshotRows(realm);
  const selected = offers.filter(o => lots.has(o.auctionId)).map(o => ({ ...o, variantKey: auctionVariantKey(o) }));
  const commodities = parseAuctionListings(regional, "commodities");
  const prices = Object.fromEntries(summarizeAuctions(commodities.filter(r => goods.has(r.itemId))));
  const checked = checkAuctionShoppingRows(rows, [], selected, prices);
  const budget = shoppingBudget(checked, budgetCopper, result.totalCopper !== null);
  return {
    intake, regionalRows: commodities.length, ...budget,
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
  const inputs = paths.map(path => {
    const file = readFileSync(path);
    const bytes = path.endsWith(".gz") ? gunzipSync(file) : file;
    sha256.push(hash("sha256", bytes));
    return JSON.parse(bytes.toString("utf8"));
  });
  const loaded = performance.now();
  const report = replayReceipt(...inputs);
  console.log(JSON.stringify({ sha256, node: process.version, ...report, loadMs: loaded - start,
    checkMs: performance.now() - loaded, peakRssKiB: process.resourceUsage().maxRSS }, null, 2));
  if (!report.exact) process.exitCode = 2;
}
