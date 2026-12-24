// Offline bridge for the SimC roster probe. Only the first socket of each
// equipped ring can change. Keeping a gem costs nothing. Removed gems are lost.
import { pathToFileURL } from "node:url";
import { readFileSync } from "node:fs";
import { parseAuctionListings } from "../lib/wow/auctionBrowser.ts";
import { summarizeAuctions } from "../lib/wow/auctionMarketSummary.ts";
import { exactCommodityCost } from "../lib/wow/auctionGearCost.ts";
import { validShoppingReceipt } from "../lib/wow/auctionShoppingCheck.ts";

export function quotePairs(installed, allowed, budgetCopper, prices) {
  const verified = new Set([240890, 240892, 240900]);
  if (!allowed.every(id => verified.has(id))) throw new Error("unsupported_gem");
  if (installed.length !== 2 || ![...installed, ...allowed].every(id => Number.isSafeInteger(id) && id > 0) ||
      !Number.isSafeInteger(budgetCopper) || budgetCopper < 0) throw new Error("invalid_probe");
  const candidates = [], excluded = { insufficient: 0, overBudget: 0 };
  for (const first of new Set([installed[0], ...allowed])) {
    for (const second of new Set([installed[1], ...allowed])) {
      const pair = [first, second];
      const demand = new Map();
      pair.forEach((id, i) => {
        if (id !== installed[i]) demand.set(id, (demand.get(id) ?? 0) + 1);
      });
      const consumables = Array.from(demand, ([itemId, quantity]) => ({
        itemId, quantity, kind: "gem",
        quotedCopper: exactCommodityCost(prices.get(itemId)?.ladder ?? [], quantity),
      }));
      if (consumables.some(row => row.quotedCopper === null)) {
        excluded.insufficient++;
        continue;
      }
      const totalCopper = consumables.reduce((sum, item) => sum + item.quotedCopper, 0);
      if (totalCopper > budgetCopper) {
        excluded.overBudget++;
        continue;
      }
      const result = { purchases: [], itemsCopper: 0, totalCopper, enhancement: { configuration: { consumables } } };
      if (!validShoppingReceipt(result, budgetCopper)) throw new Error("invalid_gem_receipt");
      candidates.push({ pair, result, budgetCopper });
    }
  }
  return { candidates, excluded };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const input = JSON.parse(readFileSync(0, "utf8"));
  const prices = summarizeAuctions(parseAuctionListings(input.market, "commodities"));
  console.log(JSON.stringify(input.installed.map(pair => quotePairs(pair, input.allowed, input.budgetCopper, prices))));
}
