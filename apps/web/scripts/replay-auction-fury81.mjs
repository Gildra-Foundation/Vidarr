// Character-level controls on the original raw snapshots. In particular do not
// import the level-90 donor's eligible lots, required levels or weapon budgets.
import assert from "node:assert/strict";
import { hash } from "node:crypto";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { gunzipSync } from "node:zlib";
import { readMarket } from "./replay-auction-region.mjs";
import { catalogRestrictions, context } from "./replay-auction-necklaces.mjs";
import { trialSlots } from "../lib/wow/auctionEquipmentTrial.ts";
import { auctionVariantKey, auctionVariantChange, supportedAuctionModifiers } from "../lib/wow/auctionItemVariant.ts";
import { variantEntity } from "../lib/wow/auctionGearDiscovery.ts";
import { normalizeGearCandidate } from "../lib/wow/gearCandidates.ts";

export const budget = 12500000;
export const input = {
  ...context,
  characterLevel: 81,
  raceId: 10,
  faction: "HORDE",
};
const slots = trialSlots(input.classId, input.specId);
const snapshots = ["eu-20261225-0622", "us-20261225-0018", "eu-20261225-0022", "us-20261225"];
const fixtures = "tests/auction/completion/fixtures";

export function slotName(slot) {
  return slot.toLowerCase().replace("finger_", "finger").replace("trinket_", "trinket");
}

export function* markets() {
  for (const snapshot of snapshots) {
    const dir = join(fixtures, snapshot);
    const region = readMarket(dir);
    const records = catalogRestrictions(region, dir, true);
    for (const [realm, market] of region.realms) {
      // The service sorts bonuses for offer lookup. Preserve the actual list
      // along with the normalized key for the simulator and receipt replay.
      const raw = gunzipSync(readFileSync(join(dir, realm + ".json.gz")));
      assert.equal(hash("sha256", raw), region.manifest.files.find((f) => f.id === realm).sha256);
      const original = new Map(JSON.parse(raw).auctions.map((x) => [x.id, x.item.bonus_lists ?? []]));
      const offers = market.offers.map((o) => ({
        ...o,
        bonusIds: original.get(o.auctionId),
      }));
      yield { snapshot, realm, market, offers, prices: region.prices, records };
    }
  }
}

export function classify(o, records) {
  if (o.buyoutCopper > budget) return "overBudget";
  const record = records.get(o.itemId);
  if (!record) return "outsideGearCatalog";
  if (!supportedAuctionModifiers(o.modifiers)) return "unknownModifier";
  const { ItemClass: cls, ItemSubClass: sub, InventoryType: inv } = record.payload;
  const possible = slots(cls, sub, Number(inv));
  if (!possible.length) return "wrongSlot";
  const entity = variantEntity(record, o);
  const candidates = possible.map((slotType) => normalizeGearCandidate(entity, { ...input, slotType }));
  const legal = candidates.filter((c) => c.eligible);
  if (!legal.length) return candidates[0].rejectionReasons[0];
  const change = auctionVariantChange(o, slotName(legal[0].slotType));
  const key = auctionVariantKey(o);
  return {
    key,
    change,
    slots: legal.map((c) => c.slotType),
    lot: [o.auctionId, o.buyoutCopper, o.quantity],
  };
}

export function plan({ snapshot, realm, market, offers, records }) {
  const { total, battlePets, bidOnly } = market.intake;
  const counts = { battlePets, bidOnly };
  const admitted = [];
  for (const o of offers) {
    const row = classify(o, records);
    if (typeof row === "string") counts[row] = (counts[row] ?? 0) + 1;
    else admitted.push(row);
  }
  assert.equal(Object.values(counts).reduce((a, b) => a + b, 0) + admitted.length, total);
  return { snapshot, realm, total, counts, admitted };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href)
  for (const market of markets()) console.log(JSON.stringify(plan(market)));
