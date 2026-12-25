import { gzipSync, gunzipSync } from "node:zlib";
import {
  measurements,
  confirmedReceipt,
  completedConfirmations,
  auditFinalists,
  receiptItems,
  checkRoleCoverage,
  compareDeckControl,
} from "./replay-auction-role-proof.mjs";
import { distinctFinalists, replayTrinketDecision } from "./replay-auction-trinket-finalists.mjs";
import { screenPurchases } from "./replay-auction-ring-combat.mjs";
import assert from "node:assert/strict";
import { hash } from "node:crypto";
import { existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { controlBuild } from "./replay-auction-control-pages.mjs";
import { join } from "node:path";
import { readMarket } from "./replay-auction-region.mjs";
import { catalogRestrictions, classifyJewelry, context } from "./replay-auction-necklaces.mjs";
import { pairedReceipts } from "./replay-auction-rings.mjs";
import { auctionVariantKey } from "../lib/wow/auctionItemVariant.ts";
import { scaledTrinketVariant } from "../lib/wow/auctionTrinketBudget.ts";

const dir = process.env.GILDRA_ROLE_MARKET,
  stage = process.argv[2];
// M47 compares both sides on one binary. Revision alone does not identify
// local DBC patches. Keep M41 untouched and check its scores independently.
const auditBuild = ["holdout", "audit"].includes(stage)
  ? await controlBuild(process.env.GILDRA_ROTATION_SIMC)
  : undefined;
if (auditBuild) {
  for (const path of [dir, join(dir, "confirmed")]) {
    const file = join(path, "build.sha256");
    if (stage === "holdout" && !existsSync(file)) {
      mkdirSync(path, { recursive: true });
      assert.ok(!readdirSync(path).some((f) => /\.(?:confirm|holdout)\.json$/.test(f)));
      writeFileSync(file, auditBuild + "\n", { flag: "wx" });
    }
    assert.equal(readFileSync(file, "utf8").trim().split(/\s+/)[0], auditBuild);
  }
}
const read = (file) => JSON.parse(readFileSync(file));
const archivePath = join("tests/auction/completion/fixtures", "role-market-m41.json.gz");
const stored = ["verify", "holdout", "audit"].includes(stage)
  ? JSON.parse(gunzipSync(readFileSync(archivePath), { maxOutputLength: 8 * 1024 * 1024 }))
  : undefined;
const controls = stored ? stored.controls : read(process.env.GILDRA_AUCTION_ARMORY_CONTROLS);
const records = {};
const summary = [
  "spec,region,realm,offers,configurations,finalists,warning,base_dps,best_finalist_or_base_dps,receipt_dps,gain_pct,copper,auction_ids,item_ids,disagreement,reasons",
];
const reference = new Map(
  readFileSync("../../docs/gildra-engine/market-role-m40.csv", "utf8")
    .trim()
    .split("\n")
    .slice(1)
    .map((line) => line.split(","))
    .filter((r) => r[2] === "750")
    .map(([spec, role, n, base, first, second, warning]) => [
      spec,
      { role, means: [base, first, second].map(Number), warning: warning === "true" },
    ]),
);
checkRoleCoverage(controls, reference);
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
const sources = markets.map(({ region }) => region.manifest.files.map((f) => f.sha256));
if (stored) assert.deepEqual(stored.sources, sources);
let maxDrift = 0,
  measured = 0,
  confirmed = 0,
  total = 0,
  receipts = 0,
  disagreements = 0,
  withWarning = 0,
  noOffers = 0;
const selected = process.argv.slice(3);
if (["verify", "pack"].includes(stage)) assert.equal(selected.length, 0);
assert.ok(selected.every((s) => controls.some((row) => row.spec === s)));
for (const row of controls) {
  if (selected.length && !selected.includes(row.spec)) continue;
  const file = (name) => join(dir, row.spec + "." + name + ".json");
  const loadPhase = (name) => (stored ? stored.records[row.spec][name] : read(file(name)));
  const data = loadPhase("metadata");
  assert.equal(data.length, 7);
  assert.equal(new Set(data.map((v) => v.key)).size, 7);
  const { plans, requests } = plan(row, data);
  const profile = hash("sha256", JSON.stringify(row));
  const input = { profile, spec: row.id, requests };
  if (stage === "prepare") {
    writeFileSync(file("full-input"), JSON.stringify(input));
    console.log(row.spec, requests.length, plans.flatMap((p) => p.markets.map((m) => m.rows.length)).join(","));
    continue;
  }
  const report = loadPhase("full");
  const full = measurements(report, "full", input);
  maxDrift = Math.max(maxDrift, compareDeckControl(reference.get(row.spec), requests, full));
  measured += full.size;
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
  assert.ok(["finish", "pack", "verify", "holdout", "audit"].includes(stage));
  const fresh = loadPhase("confirm");
  const checked = measurements(fresh, "confirm", confirm);
  confirmed += checked.size;
  if (stage === "holdout" || stage === "audit") {
    // Keep the 2,000-iteration baseline as an independent replay control.
    // The remaining rows never entered any realm's finalist set.
    const extra = { ...input, requests: requests.filter((r) => r.key === "+" || !checked.has(r.key)) };
    assert.equal(extra.requests.length + checked.size - 1, requests.length);
    if (stage === "audit") {
      const remaining = measurements(read(file("holdout")), "confirm", extra);
      const repeated = measurements(read(join(dir, "confirmed", row.spec + ".confirm.json")), "confirm", confirm);
      assert.deepEqual(repeated, checked, "finalist scores changed since M41: " + row.spec);
      const scores = completedConfirmations(repeated, remaining, requests);
      const decisions = loadPhase("decisions");
      const audits = plans.flatMap((p) =>
        p.groups.map((group, i) => {
          const market = p.markets[i],
            region = p.region.manifest.region,
            realm = market.realm;
          const [d] = decisions.filter((r) => r.realm === realm && r.region === region);
          assert.ok(d && d.configs === market.rows.length);
          const keys = group.best.map((r) => r.configuration.key);
          assert.equal(keys.length, d.finalists);
          return { region, realm, ...auditFinalists(market.rows, keys, scores, d.receipt) };
        }),
      );
      assert.equal(audits.length, 7);
      writeFileSync(file("audit"), JSON.stringify({ build: auditBuild, spec: row.spec, audits }, null, 2) + "\n");
      console.log(row.spec, audits.filter((a) => a.hit).length, audits.filter((a) => a.offers).length);
      continue;
    }
    writeFileSync(join(dir, "confirmed", row.spec + ".confirm-input.json"), JSON.stringify(confirm));
    writeFileSync(file("holdout-input"), JSON.stringify(extra));
    console.log(row.spec, extra.requests.length - 1);
    continue;
  }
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
      const r = result.receipt;
      const itemIds = r ? receiptItems(r, p.region.realms.get(m.realm).offers, auctionVariantKey, 12500000) : [];
      summary.push(
        [
          row.spec,
          result.region,
          m.realm,
          result.offers,
          result.configs,
          result.finalists,
          warning,
          result.base.toFixed(3),
          result.best.toFixed(3),
          r?.dps.toFixed(3),
          r ? ((r.dps / result.base - 1) * 100).toFixed(4) : "",
          r?.copper,
          r?.auctions.join("|"),
          itemIds.join("|"),
          !!result.disagreement,
          result.reasons.join("|"),
        ].join(","),
      );
      decisions.push(result);
    }
  }
  assert.equal(decisions.length, 7);
  if (stage === "finish") writeFileSync(file("decisions"), JSON.stringify(decisions));
  else {
    assert.deepEqual(decisions, loadPhase("decisions"));
    records[row.spec] = { metadata: data, full: report, confirm: fresh, decisions };
  }
  total += decisions.length;
  receipts += decisions.filter((r) => r.receipt).length;
  disagreements += decisions.filter((r) => r.disagreement).length;
  withWarning += decisions.filter((r) => r.warning).length;
  noOffers += decisions.filter((r) => !r.offers).length;
  console.log(row.spec, decisions.filter((r) => r.receipt).length, decisions.filter((r) => r.disagreement).length);
}

if (stage === "pack" || stage === "verify") {
  assert.equal(measured, 38 * 49);
  assert.equal(total, 38 * 7);
  assert.equal(noOffers, 38);
  const csvPath = "../../docs/gildra-engine/market-role-m41.csv";
  const csv = summary.join("\n") + "\n";
  if (stage === "verify") assert.equal(readFileSync(csvPath, "utf8"), csv);
  if (stage === "pack") {
    writeFileSync(csvPath, csv);
    writeFileSync(archivePath, gzipSync(JSON.stringify({ sources, controls, records }), { level: 9 }));
  }
}
if (!["prepare", "holdout", "audit"].includes(stage))
  console.log(
    JSON.stringify({ measured, confirmed, total, receipts, disagreements, withWarning, noOffers, maxDrift }),
  );
