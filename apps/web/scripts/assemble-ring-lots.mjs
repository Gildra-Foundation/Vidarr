// Offline adapter. The Python parent owns the pinned SimC process and profiles.
import { ringUpgrades } from "./price-ring-upgrades.mjs";
import { createInterface } from "node:readline";
import { parseAuctionSnapshotRows } from "../lib/wow/auctionMarket.ts";
import { auctionVariantKey } from "../lib/wow/auctionItemVariant.ts";
import { equipmentCompatibility } from "../lib/wow/gearCompatibility.ts";
import { assembleAuctionGear, auctionGearPurchase, auctionPlanCost } from "../lib/wow/auctionGearPlanner.ts";
import { receiptChecker } from "./replay-auction-receipt.mjs";

const slots = ["FINGER_1", "FINGER_2"];
const input = createInterface({ input: process.stdin })[Symbol.asyncIterator]();
async function receive() {
  const { done, value } = await input.next();
  if (done) throw new Error("Missing simulator response");
  return JSON.parse(value);
}

const { market, specId, classId, regional, engine } = await receive();
const { budgetCopper } = market;
const { offers, intake } = parseAuctionSnapshotRows(market);
const checkBare = receiptChecker(offers, {});
const affordable = offers.filter(o => o.buyoutCopper <= budgetCopper);
const variants = new Map(affordable.map(o => [auctionVariantKey(o), o]));
console.log(JSON.stringify({ variants: Object.fromEntries(variants) }));
const { metadata, loadout } = await receive();
const expand = regional ? ringUpgrades(offers, regional, metadata, engine) : null;
const options = affordable.flatMap(offer => {
  const key = auctionVariantKey(offer);
  const item = metadata[key];
  if (!item || item.id !== offer.itemId || item.inventory_type !== 11 || item.required_level > 90 ||
      item.required_profession_id || item.unknown_bonus_count !== 0 || !item.unique_equipped ||
      offer.contextId || offer.modifiers.length) throw new Error("Unverified ring");
  return slots.map(slotType => {
    const identity = { slotType, itemClassId: item.item_class, itemSubclassId: item.item_subclass,
      inventoryType: item.inventory_type };
    if (equipmentCompatibility({ ...identity, specId, classId })) throw new Error("Incompatible ring");
    const candidate = { ...identity, itemId: item.id, name: item.name, eligible: true,
      compatibility: { specId }, constraints: { requiredLevel: item.required_level, uniqueEquipped: true },
      variants: [{ key, itemLevel: item.ilevel, bonusIds: offer.bonusIds, contextId: offer.contextId, modifiers: offer.modifiers }] };
    return { id: offer.auctionId + ":" + slotType, candidate, auctionId: offer.auctionId,
      costCopper: offer.buyoutCopper, quantity: offer.quantity, variantKey: key };
  });
});

async function measure(receipt) {
  console.log(JSON.stringify({ receipt }));
  return receive();
}

async function simulate(selection) {
  const itemsCopper = auctionPlanCost(selection);
  const result = { purchases: selection.map(auctionGearPurchase), itemsCopper, totalCopper: itemsCopper };
  const receipt = { result, budgetCopper };
  if (!checkBare(receipt).exact) throw new Error("Receipt mismatch");
  const bare = await measure(receipt);
  if (expand) await expand(receipt, bare, measure);
  return bare;
}

const { result } = await assembleAuctionGear({
  searchId: "offline-ring-lots", specId, selectedSlots: slots, options, loadout, budgetCopper,
  market: { sourceUpdatedAt: new Date().toISOString() }, signal: new AbortController().signal,
  maxNewSimulations: 1000, simulate,
});
if (!result.exhaustiveComplete || result.searchLimited) throw new Error("Incomplete ring search");
console.log(JSON.stringify({ complete: true, intake, overBudget: offers.length - affordable.length,
  purchases: result.purchases, spentCopper: result.spentCopper, comparison: result.comparison }));
