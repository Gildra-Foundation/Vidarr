import { measurements, confirmedReceipt } from "./replay-auction-role-proof.mjs";
import { distinctFinalists, replayTrinketDecision } from "./replay-auction-trinket-finalists.mjs";
import { screenPurchases } from "./replay-auction-ring-combat.mjs";
import assert from "node:assert/strict";
import { hash } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { readMarket } from "./replay-auction-region.mjs";
import { catalogRestrictions, classifyJewelry, context } from "./replay-auction-necklaces.mjs";
import { pairedReceipts } from "./replay-auction-rings.mjs";
import { auctionVariantKey } from "../lib/wow/auctionItemVariant.ts";
import { scaledTrinketVariant } from "../lib/wow/auctionTrinketBudget.ts";

const dir = process.env.GILDRA_ROLE_MARKET,
  stage = process.argv[2];
const read = (file) => JSON.parse(readFileSync(file));
const controls = read(process.env.GILDRA_AUCTION_ARMORY_CONTROLS);
const decks = [245750, 245829, 245846, 245855];
const slots = ["TRINKET_1", "TRINKET_2"];
const snapshots = ["eu-20261225-0622", "us-20261225-0018"];
function load(snapshot) {
  const path = join("tests/auction/completion/fixtures", snapshot);
  const region = readMarket(path);
  const catalog = catalogRestrictions(region, path, true);
  const references = new Map(
    read(join(path, "trinkets/trinket.references.json"))
      .filter((x) => decks.includes(x.offer.itemId))
      .map((r) => [r.offer.itemId, r]),
  );
  assert.equal(references.size, decks.length);
  const lots = [];
  for (const [realm, m] of region.realms) {
    m.offers = m.offers.filter((o) => decks.includes(o.itemId) && o.buyoutCopper <= 12500000);
    for (const lot of m.offers) {
      assert.ok(
        (!lot.bonusIds.length || lot.bonusIds.join(",") === "13669") && !lot.modifiers.length && !lot.contextId,
        JSON.stringify(lot),
      );
      lots.push({ realm, auction: lot.auctionId, item: lot.itemId, key: auctionVariantKey(lot), lot });
    }
  }
  return { region, catalog, references, lots };
}
const markets = snapshots.map(load);

function plan(row, data) {
  const metadata = new Map(data.map((v) => [v.key, v]));
  const equipped = row.equipment
    .filter((i) => slots.includes(i.slot.type))
    .map((i) => ({
      itemId: i.item.id,
      slotType: i.slot.type,
      inventoryType: 12,
      itemSubclassId: 0,
      uniqueEquipped: true,
    }));
  assert.equal(equipped.length, 2);
  const changes = new Map();
  const plans = markets.map(({ region, catalog, references, lots }) => {
    const model = { variants: new Map(), candidates: new Map(), lots: [] };
    const proof = new Map();
    for (const [id, ref] of references) {
      assert.deepEqual(ref.offer.bonusIds, id === 245855 ? [] : [13669]);
      assert.ok(!ref.offer.contextId && !ref.offer.modifiers.length);
      proof.set(auctionVariantKey(ref.offer), metadata.get(id === 245855 ? String(id) : id + "-ref"));
    }
    for (const { lot, key, ...rest } of lots) {
      if (!model.variants.has(key)) {
        const native = metadata.get(String(lot.itemId) + (lot.bonusIds.length ? "-ref" : ""));
        assert.equal(native.itemId, lot.itemId);
        model.variants.set(key, { ...native, key });
        const verdict = classifyJewelry(lot, key, {
          ...model,
          catalog,
          references,
          proof,
          scaled: true,
          name: "trinket",
          variantCheck: scaledTrinketVariant,
          context: {
            ...context,
            slotType: slots[0],
            specId: row.id,
            classId: row.classId,
            raceId: row.race,
            faction: [2, 6, 8, 10].includes(row.race) ? "HORDE" : "ALLIANCE",
          },
        });
        assert.equal(verdict, "native_effect_pending", row.spec + " " + lot.itemId + " " + verdict);
        changes.set(key, { itemId: lot.itemId, bonusIds: lot.bonusIds });
      }
      model.lots.push({ ...rest, key, reason: "admitted" });
    }
    return {
      region,
      markets: [...region.realms.keys()].map((realm) =>
        pairedReceipts(region, model, realm, 1250, row.id, equipped, slots),
      ),
    };
  });
  const keys = [
    ...new Set(["+", ...plans.flatMap((p) => p.markets.flatMap((m) => m.rows.map((r) => r.key)))]),
  ].sort();
  const requests = keys.map((key) => ({
    key,
    gearChanges: key.split("+").flatMap((k, i) => (k ? [{ slot: "trinket" + (i + 1), ...changes.get(k) }] : [])),
  }));
  return { plans, requests };
}
assert.equal(controls.length, 38);
const selected = process.argv.slice(3);
assert.ok(selected.every((s) => controls.some((row) => row.spec === s)));
for (const row of controls) {
  if (selected.length && !selected.includes(row.spec)) continue;
  const file = (name) => join(dir, row.spec + "." + name + ".json");
  const data = read(file("metadata"));
  const { plans, requests } = plan(row, data);
  const profile = hash("sha256", JSON.stringify(row));
  const input = { profile, spec: row.id, requests };
  if (stage === "prepare") {
    writeFileSync(file("full-input"), JSON.stringify(input));
    console.log(row.spec, requests.length, plans.flatMap((p) => p.markets.map((m) => m.rows.length)).join(","));
    continue;
  }
  const full = measurements(read(file("full")), "full", input);
  const finalists = new Set(["+"]);
  for (const p of plans) {
    p.input = input;
    const scenarios = p.markets.map((m) => screenPurchases(m, "+", m.rows, full, false));
    const selection = distinctFinalists(p, scenarios, full, false);
    for (const key of selection.keys) finalists.add(key);
    p.groups = selection.results;
  }
  const confirm = { ...input, requests: requests.filter((r) => finalists.has(r.key)) };
  if (stage === "select") {
    writeFileSync(file("confirm-input"), JSON.stringify(confirm));
    console.log(row.spec, confirm.requests.length);
    continue;
  }
  assert.equal(stage, "finish");
  const checked = measurements(read(file("confirm")), "confirm", confirm);
  const decisions = [];
  for (const p of plans) {
    for (const [index, group] of p.groups.entries()) {
      const m = p.markets[index];
      const decision = await replayTrinketDecision(p.region, p, group, full, checked);
      const keys = ["+", ...group.best.map((r) => r.configuration.key)];
      const best = keys.toSorted((a, b) => checked.get(b).dps - checked.get(a).dps)[0];
      const purchase = decision.recommendations[0];
      const warning = keys.some((k) => full.get(k).simcModelWarningV1 || checked.get(k).simcModelWarningV1);
      const result = {
        region: p.region.manifest.region,
        realm: m.realm,
        offers: m.offers.length,
        physical: m.physical,
        conflicts: m.conflicts,
        configs: m.rows.length,
        finalists: keys.length - 1,
        warning,
        base: checked.get("+").dps,
        best: checked.get(best).dps,
        reasons: decision.reasons,
      };
      if (purchase) {
        const k = purchase.configuration.key;
        assert.ok(keys.includes(k));
        const score = checked.get(k);
        if (!confirmedReceipt(k, keys, checked, decision.reasons)) result.disagreement = true;
        else
          result.receipt = {
            key: k,
            copper: purchase.configuration.totalCopper,
            auctions: purchase.purchases.map((x) => x.auctionId),
            dps: score.dps,
          };
      }
      decisions.push(result);
    }
  }
  writeFileSync(file("decisions"), JSON.stringify(decisions));
  console.log(row.spec, decisions.filter((r) => r.receipt).length, decisions.filter((r) => r.disagreement).length);
}
