import assert from "node:assert/strict";
import { hash } from "node:crypto";

export function measurements(actual, phase, input) {
  assert.ok(["full", "confirm"].includes(phase));
  assert.equal(actual.sha256, hash("sha256", JSON.stringify(input)));
  assert.deepEqual(
    Object.keys(actual.scores).sort(),
    input.requests.map((r) => r.key),
  );
  return new Map(
    Object.entries(actual.scores).map(([key, v]) => {
      assert.equal(v.engine, "SimulationCraft 1210-01 · 18428cd");
      assert.equal(v.iterations, phase === "full" ? 750 : 2000);
      assert.equal(v.confidence, 95);
      assert.ok(Number.isFinite(v.dpsMean) && v.dpsMean > 0 && Number.isFinite(v.dpsError) && v.dpsError >= 0);
      return [
        key,
        { dps: v.dpsMean, dpsError: v.dpsError, ...(v.simcModelWarningV1 ? { simcModelWarningV1: true } : {}) },
      ];
    }),
  );
}

// The service may already have decided after 750 iterations. Independently
// require separation from every other finalist in the fresh 2,000-run pass.
// Only an already proven slot swap can share the same shopping list.
export function confirmedReceipt(key, keys, scores, reasons) {
  const winner = scores.get(key);
  assert.ok(key !== "+" && keys.includes(key) && keys.includes("+"));
  const mirror = key.split("+").reverse().join("+");
  return keys.every((other) => {
    if (other === key) return true;
    const score = scores.get(other);
    if (
      other === mirror &&
      key.split("+").every(Boolean) &&
      reasons.includes("trinket_order_unresolved") &&
      !score.simcModelWarningV1 &&
      !winner.simcModelWarningV1
    ) {
      const base = scores.get("+");
      return !base.simcModelWarningV1 && score.dps - base.dps > 3.6 * Math.hypot(score.dpsError, base.dpsError);
    }
    return winner.dps - score.dps > 3.6 * Math.hypot(winner.dpsError, score.dpsError);
  });
}

// Compare the service's single-row M40 controls with the same deck inside
// the larger M41 profilesets. The recorded means have three decimal places.
export function compareDeckControl(row, requests, scores) {
  const keys = ["+"];
  for (const slot of ["trinket1", "trinket2"]) {
    const matches = requests.filter(
      ({ gearChanges: changes }) =>
        changes.length === 1 &&
        changes[0].slot === slot &&
        changes[0].itemId === 245855 &&
        !changes[0].bonusIds.length,
    );
    assert.equal(matches.length, 1, slot);
    keys.push(matches[0].key);
  }
  const measured = keys.map((key) => scores.get(key));
  assert.equal(
    measured.some((m) => m.simcModelWarningV1),
    row.warning,
  );
  const delta = measured.map(({ dps }, i) => Math.abs(dps - row.means[i]));
  assert.ok(
    delta.every((x) => x <= 0.000500001),
    JSON.stringify(delta),
  );
  return Math.max(...delta);
}

export function checkRoleCoverage(controls, reference) {
  assert.equal(controls.length, 38);
  assert.equal(new Set(controls.map((row) => row.id)).size, 38);
  assert.equal(reference.size, 38);
  assert.deepEqual(controls.map((r) => r.spec).sort(), [...reference.keys()].sort());
}

// Resolve receipts against the source realm, independent of the planner's
// candidate and purchase objects. Prices are buyouts for the entire lot.
export function receiptItems(receipt, offers, variantKey, budget) {
  const keys = receipt.key.split("+");
  assert.equal(keys.length, 2);
  assert.ok(keys.some(Boolean));
  assert.equal(receipt.auctions.length, keys.filter(Boolean).length);
  assert.equal(new Set(receipt.auctions).size, receipt.auctions.length);
  let cost = 0;
  const items = receipt.auctions.map((id) => {
    const lots = offers.filter((o) => o.auctionId === id);
    assert.equal(lots.length, 1);
    const [lot] = lots;
    assert.ok(lot.quantity >= 1 && Number.isSafeInteger(lot.buyoutCopper) && lot.buyoutCopper > 0);
    cost += lot.buyoutCopper;
    return lot;
  });
  assert.deepEqual(items.map(variantKey).sort(), keys.filter(Boolean).sort());
  assert.equal(cost, receipt.copper);
  assert.ok(cost <= budget);
  return items.map((o) => o.itemId);
}

// Both sets use the identical deterministic confirmation stream. Only the
// equipped baseline may overlap. Never substitute first-pass scores here.
export function completedConfirmations(checked, extra, requests) {
  assert.deepEqual(extra.get("+"), checked.get("+"));
  assert.ok(checked.has("+"));
  const scores = new Map(checked);
  for (const [key, score] of extra) {
    if (key === "+") continue;
    assert.ok(!scores.has(key), "unexpected overlap");
    scores.set(key, score);
  }
  assert.deepEqual([...scores.keys()].sort(), requests.map((r) => r.key).sort());
  return scores;
}

// Keep the best purchasable replacement separate from keeping current gear.
// This is strict configuration recall. A slot swap is not an exact hit.
export function auditFinalists(rows, shortlist, scores, receipt) {
  const all = rows.map((r) => r.key);
  assert.equal(new Set(all).size, all.length);
  assert.ok(!all.includes("+"));
  assert.ok(shortlist.length <= 5 && new Set(shortlist).size === shortlist.length);
  assert.ok(shortlist.every((k) => all.includes(k)));
  assert.ok(!receipt || shortlist.includes(receipt.key));
  if (!all.length) return { offers: false };
  assert.ok(shortlist.length);
  const score = (k) => scores.get(k).dps;
  const best = (keys) => Math.max(...keys.map(score));
  const maximum = best(all),
    selected = best(shortlist),
    base = score("+");
  const overall = Math.max(maximum, base);
  const warning = ["+", ...all].some((k) => !!scores.get(k).simcModelWarningV1);
  const result = {
    offers: true,
    warning,
    hit: maximum === selected,
    upgrade: maximum > base,
    winner: all.filter((k) => score(k) === maximum),
    lossPct: (100 * (overall - Math.max(selected, base))) / base,
  };
  if (receipt) {
    assert.equal(receipt.dps, score(receipt.key));
    result.receiptLossPct = (100 * (overall - receipt.dps)) / base;
    result.receiptSeparated = confirmedReceipt(receipt.key, ["+", ...all], scores, []);
  }
  return result;
}
