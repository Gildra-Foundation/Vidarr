import { harness, character, armory } from "../reliability/market-harness.mjs";
import assert from "node:assert/strict";
import test from "node:test";
import { talentSpecThemes } from "../../../lib/talentSpecThemes.ts";
import { auctionDamageScope } from "../../../lib/wow/auctionDamage.ts";

test("the market exposes only verified Armory damage roles", () => {
  const slugs = scope => talentSpecThemes.filter(theme => auctionDamageScope(theme) === scope)
    .map(theme => theme.slug).sort();
  assert.equal(slugs("damage").length, 26);
  assert.deepEqual(slugs("personal"), [
    "augmentation-evoker", "blood-death-knight", "brewmaster-monk", "guardian-druid",
    "protection-paladin", "protection-warrior", "restoration-druid", "restoration-shaman",
    "vengeance-demon-hunter",
  ]);
  assert.deepEqual(slugs("experimental-priest"), ["discipline-priest"]);
  assert.deepEqual(slugs("blizzard"), ["holy-priest", "preservation-evoker"]);
  assert.deepEqual(slugs(null), [
    "holy-paladin", "mistweaver-monk",
  ]);
  assert.equal(auctionDamageScope(undefined), null);
  assert.equal(auctionDamageScope({specId: 9999, role: "tank"}), null);
});

test("the snapshot runner admits the same 38 roles as the form", async () => {
  const { runner, signal, progress } = await harness();
  for (const theme of talentSpecThemes) {
    const load = combatPolicy => runner.createAuctionGearContextFromSnapshot(
      { locale: "en", budgetCopper: 1000, scenario: "single-target", selectedSlots: ["WRIST"], combatPolicy },
      { ...character, playableClass: { id: theme.classId } },
      { ...armory, activeSpecializationId: theme.specId }, "synthetic", signal(), progress);
    const scope = auctionDamageScope(theme);
    if (!scope) {
      await assert.rejects(load(), /damage_specialization_required/);
      continue;
    }
    const context = await load();
    assert.equal(context.specSlug, theme.slug);
    if (scope !== "damage") {
      await assert.rejects(load({ spec: theme.slug }), /damage_specialization_required/);
    }
  }
});
