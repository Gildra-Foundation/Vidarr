// M82, intake only. Reuse the snapshot reader, never the level-81 class/race filter.
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import { budget, markets, slotName } from "./replay-auction-fury81.mjs";
import { context } from "./replay-auction-necklaces.mjs";
import { trialSlots } from "../lib/wow/auctionEquipmentTrial.ts";
import { auctionVariantKey, auctionVariantChange, supportedAuctionModifiers } from "../lib/wow/auctionItemVariant.ts";
import { variantEntity } from "../lib/wow/auctionGearDiscovery.ts";
import { normalizeGearCandidate } from "../lib/wow/gearCandidates.ts";

export const input = { ...context, characterLevel: 90, raceId: 36, faction: "HORDE" };
const slots = trialSlots(input.classId, input.specId);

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
  return {
    key: auctionVariantKey(o),
    change: auctionVariantChange(o, slotName(legal[0].slotType)),
    slots: legal.map((c) => c.slotType),
    lot: [o.auctionId, o.buyoutCopper, o.quantity],
  };
}

export function intake({ snapshot, realm, market, offers, records }) {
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
  for (const market of markets()) console.log(JSON.stringify(intake(market)));
