import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  socketDomain,
  enumerateSocketPairs,
  collectSocketFrontier,
  verifySocketFrontier,
  replaySocketCursor,
  withdrawSocketGem,
  confirmOwned,
} from "../../../scripts/replay-auction-socket-pairs.mjs";
import { screenSockets } from "../../../scripts/screen-auction-socket-pairs.mjs";

for (const [mode, count, budgets] of [
  ["equipped", 2898, 3909],
  ["empty", 2373, 3193],
]) {
  test("Eversong priced sockets and shoulder combinations with " + mode + " slots", async () => {
    const domain = socketDomain(mode);
    const rows = enumerateSocketPairs(domain);
    assert.equal(rows.length, count);
    const { frontier, ceiling, top, missing } = await collectSocketFrontier(domain, rows);
    assert.equal(ceiling, 9824900);
    assert.equal(missing, 297);
    const audit = verifySocketFrontier(domain, rows, frontier);
    assert.equal(audit.budgets, budgets);
    const result = await replaySocketCursor(domain, ceiling, frontier);
    assert.equal(result.status, "ready");
    assert.equal(result.equipment, 96);
    assert.ok(result.reasons.includes("price_unknown_or_insufficient_quantity"));
    assert.deepEqual(result.coverage, { requested: 339, missing: 264 });
    const stock = await withdrawSocketGem(domain, rows, ceiling, frontier, result.checkpoint);
    assert.notEqual(stock.removed, stock.replacement);
    if (mode === "equipped") {
      assert.deepEqual(frontier.confirmedBreakpoints, [27600, 35800, 899900, 1760000, 3285000]);
      assert.equal(frontier.at(27599).confirmed, undefined);
      assert.equal(frontier.at(27600).confirmed.configuration.consumables[0].itemId, 240877);
      assert.equal(stock.removed, 240983);
      assert.equal(stock.replacement, 240891);
      assert.equal(stock.spent, 1760000);
      const confirmation = await confirmOwned(domain, top, ceiling);
      assert.deepEqual(confirmation.selected, [240983, 240891, 240893, 240982, 240860]);
      assert.equal(confirmation.confirmed.length, 6);
      assert.equal(confirmation.winner, 240983);
      assert.equal(confirmation.cheapest.copper, 18600);
      assert.equal(confirmation.driftStats.prices, 66);
      assert.equal(confirmation.driftStats.hit, 28);
      assert.equal(confirmation.driftStats.significantLosses, 0);
      assert.deepEqual(confirmation.reasons, ["purchase_unresolved"]);
      assert.equal(confirmation.recommendations, 0);
      assert.deepEqual(
        confirmation.comparable.map((c) => c[0]),
        [899900, 2420500, 2600000, 3285000],
      );
    } else {
      assert.ok(audit.changed > 0 && audit.paired > 0);
      assert.equal(audit.gemOnly, 0);
    }
    const trial = screenSockets(rows, mode, "multiply");
    assert.equal(trial.bare, 96);
    assert.equal(trial.samples, 75);
    assert.equal(trial.heldOut, mode === "equipped" ? 2175 : 1725);
  });
}
test("a missing or unrelated native score set cannot pass as full coverage", () => {
  const text = readFileSync(
    new URL("./fixtures/eversong/sockets.measurements.jsonl", import.meta.url),
    "utf8",
  ).trimEnd();
  const lines = text.split("\n");
  assert.throws(() => socketDomain("empty", lines.slice(0, -1).join("\n")), assert.AssertionError);
  const header = JSON.parse(lines[0]);
  header.sources.reverse();
  lines[0] = JSON.stringify(header);
  assert.throws(() => socketDomain("equipped", lines.join("\n")), assert.AssertionError);
});
