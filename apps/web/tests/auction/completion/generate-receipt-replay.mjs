// Reproducible offline memory probe. Write only to a new directory.
import { mkdirSync, writeFileSync } from "node:fs";
import { gzipSync } from "node:zlib";
import { join } from "node:path";
import { auctionVariantKey } from "../../../lib/wow/auctionItemVariant.ts";

const directory = process.argv[2];
mkdirSync(directory);
function save(name, value) {
  writeFileSync(join(directory, name + ".json.gz"), gzipSync(JSON.stringify(value)), { flag: "wx" });
}
const modifiers = [{ type: 9, value: 80 }];
const variantKey = auctionVariantKey({ itemId: 21, contextId: 5, bonusIds: [3, 7], modifiers });
const purchases = ["FINGER_1", "FINGER_2"].map(slotType =>
  ({ slotType, itemId: 21, auctionId: 11, quantity: 2, variantKey, lotCostCopper: 90 }));
const consumables = [{ kind: "gem", itemId: 42, quantity: 3, quotedCopper: 24 }];
save("receipt", { budgetCopper: 114, result: { purchases, itemsCopper: 90, totalCopper: 114,
  enhancement: { configuration: { consumables } } } });
const auctions = Array.from({ length: 250000 }, (_, i) =>
  ({ id: i + 1, item: { id: 100 + i % 3000 }, buyout: 200, quantity: 1 }));
auctions[10] = { id: 11, item: { id: 21, context: 5, bonus_lists: [7, 3], modifiers }, quantity: 2, buyout: 90 };
save("realm", { auctions });
save("regional", { auctions: Array.from({ length: 250000 }, (_, i) =>
  ({ id: i + 1, item: { id: i < 3 ? 42 : 100 + i % 3000 }, unit_price: i ? 10 : 4, quantity: 1 })) });
