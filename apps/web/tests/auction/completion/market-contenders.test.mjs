import test from "node:test";
import assert from "node:assert/strict";
import { contenderBand } from "../../../scripts/replay-auction-cold.mjs";
function row(k, dps, dpsError, cost) {
  return {
    configuration: { status: "priced", itemsCopper: cost, totalCopper: cost, key: String(k) },
    cost,
    scores: [{ dps, dpsError }],
  };
}
function brute(rows) {
  const margin = (s) => (s.dpsError === undefined ? s.dps * 0.01 : s.dpsError * 2);
  const lower = Math.max(...rows.map(({ scores: [s] }) => s.dps - margin(s)));
  const overlaps = rows.filter(({ scores: [s] }) => s.dps + margin(s) >= lower);
  const sorted = rows
    .slice()
    .sort(
      (a, b) =>
        b.scores[0].dps - a.scores[0].dps ||
        a.cost - b.cost ||
        a.configuration.key.localeCompare(b.configuration.key),
    );
  const keys = (values) => values.map((r) => r.configuration.key);
  return new Set([...keys(overlaps), ...[...new Set(keys(sorted))].slice(0, 5)]);
}
test("compaction preserves the exhaustive uncertainty band, price ties and five cheapest distinct finalists", () => {
  const rows = Array.from({ length: 5000 }, (_, i) =>
    row(i, i + 1, i % 3 ? i % 17 : undefined, 1 + Math.floor(i / 250)),
  );
  rows.push(row(4999, 5000, 4999 % 17, 1), row("boundary", 1000, 2500, 20));
  for (const input of [rows, rows.slice().reverse()]) {
    assert.deepEqual(new Set(contenderBand(input)), brute(input));
    let visits = 0;
    contenderBand(input, (keys, cost) => {
      assert.equal(cost, ++visits);
      assert.deepEqual(new Set(keys), brute(input.filter((r) => r.cost <= cost)));
    });
    assert.equal(visits, 20);
  }
  assert.deepEqual(contenderBand([]), []);
});
test("all equal predictions survive repeated compaction", () => {
  const rows = Array.from({ length: 2049 }, (_, i) => row(i, 100, undefined, 10));
  assert.equal(contenderBand(rows).length, rows.length);
});
