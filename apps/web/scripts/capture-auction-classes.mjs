import { gunzipSync } from "node:zlib";
import { join } from "node:path";
import { readFileSync, writeFileSync } from "node:fs";
import { auctionApplicationToken } from "../lib/wow/auctionBrowserData.ts";
import { fetchAuctionItemReference } from "../lib/wow/auctionItemReference.ts";

const root = process.argv[2];
const { items, sources } = JSON.parse(gunzipSync(readFileSync(join(root, "classes.json.gz"))));
const { region } = JSON.parse(readFileSync(join(root, "manifest.json")));
const missing = Object.entries(items).filter(([, [a, b]]) => !a || !b || a.some((x, i) => x !== b[i]));
const facts = {};
if (missing.length > 100) throw Error("review_large_catalog_gap");
try {
  if (process.env.VIDARR_GILDRA_DEV === "1") {
    const { connectDev } = await import("../../../local/gildra-dev.mjs");
    await connectDev();
  }
  const token = await auctionApplicationToken();
  for (const [key] of missing) {
    const id = Number(key);
    if (!Number.isSafeInteger(id) || id < 1) throw Error("invalid_item_id");
    const r = await fetchAuctionItemReference(region, id, "en_GB", token, new AbortController().signal);
    if (r.status === 404) {
      facts[id] = null;
      continue;
    }
    if (!r.ok) throw Error("item_status_" + r.status);
    const row = await r.json();
    if (
      row.id !== id ||
      !Number.isSafeInteger(row.item_class?.id) ||
      row.item_class.id < 0 ||
      !row.inventory_type?.type
    )
      throw Error("invalid_item_class_" + id);
    facts[id] = {
      id: row.id,
      item_class: { id: row.item_class.id },
      inventory_type: { type: row.inventory_type.type },
      is_equippable: row.is_equippable,
    };
  }
  writeFileSync(join(root, "class-references.json"), JSON.stringify({ sources, region, facts }, null, 2) + "\n", {
    flag: "wx",
    mode: 0o600,
  });
  console.log(Object.keys(facts).length);
} catch (e) {
  console.error(e.message);
  process.exitCode = 1;
}
if (process.env.VIDARR_GILDRA_DEV === "1") process.exit(process.exitCode ?? 0);
