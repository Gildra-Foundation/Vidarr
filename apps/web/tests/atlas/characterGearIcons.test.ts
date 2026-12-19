import assert from "node:assert/strict";
import { test } from "node:test";
import { getBattleNetCharacterDetails } from "../../lib/wow/battleNetCharacterDetails";
import type { BattleNetCharacter } from "../../lib/wow/battleNetCharacters";

test("equipment resolves missing and obsolete media links by ID without losing other slots", async (t) => {
  const character = { name: "Test", region: "eu", realm: { slug: "test" } } as BattleNetCharacter;
  const icon = "https://render.worldofwarcraft.com/eu/icons/56/5465208.jpg";
  const requested: number[] = [];
  t.mock.method(globalThis, "fetch", async (input: string) => {
    const url = new URL(input);
    assert.equal(url.origin, "https://eu.api.blizzard.com");
    if (url.pathname.endsWith("/equipment")) return Response.json({ equipped_items: [
      { item: { id: 235946 } },
      { item: { id: 235944 }, media: { id: 235944, key: { href: "https://example.invalid/obsolete" } } },
      { item: { id: 256224 } },
    ] });
    if (url.pathname.endsWith("/specializations")) return Response.json({ active_specialization: { id: 258 } });
    if (url.pathname.startsWith("/data/wow/media/item/")) {
      assert.equal(url.searchParams.get("namespace"), "static-eu");
      const id = Number(url.pathname.split("/").at(-1));
      requested.push(id);
      if (id === 256224) return new Response(null, { status: 503 });
      return Response.json({ assets: [{ key: "icon", value: icon }] });
    }
    return Response.json({ id: 1, active_spec: { name: "Shadow" } });
  });
  const result = await getBattleNetCharacterDetails("test", character, "ru");
  assert.deepEqual(requested, [235946, 235944, 256224]);
  assert.deepEqual(result.equipment.map(item => item.iconUrl), [icon, icon, undefined]);
});

test("profile calls have deadlines and a failed required endpoint stays unavailable", async (t) => {
  const character = { name: "Test", region: "eu", realm: { slug: "test" } } as BattleNetCharacter;
  const signals: Array<AbortSignal | null | undefined> = [];
  t.mock.method(globalThis, "fetch", async (_input: string, init: RequestInit) => {
    signals.push(init.signal);
    throw new Error("offline");
  });
  await assert.rejects(getBattleNetCharacterDetails("offline", character, "en"), { code: "unavailable", status: 503 });
  assert.equal(signals.length, 7);
  assert.ok(signals.every(signal => signal instanceof AbortSignal));
});

test("concurrent item media reads share work within a token and retry failures", async (t) => {
  const character = { name: "Test", region: "eu", realm: { slug: "test" } } as BattleNetCharacter;
  let calls = 0;
  t.mock.method(globalThis, "fetch", async (input: string) => {
    const path = new URL(input).pathname;
    if (path.endsWith("/equipment")) return Response.json({ equipped_items: [{ item: { id: 700001 } }, { item: { id: 700001 } }] });
    if (path.endsWith("/specializations")) return Response.json({ active_specialization: { id: 258 } });
    if (path.startsWith("/data/wow/media/item/")) {
      calls++;
      return new Response(null, { status: 429 });
    }
    return Response.json({ id: 1, active_spec: { name: "Shadow" } });
  });
  const read = (token: string) => getBattleNetCharacterDetails(token, character, "ru");
  await Promise.all([read("a"), read("a"), read("b")]);
  assert.equal(calls, 2);
  await read("a");
  assert.equal(calls, 3);
});

test("equipment media can start while statistics are still pending", async (t) => {
  const character = { name: "Test", region: "eu", realm: { slug: "test" } } as BattleNetCharacter;
  const stats = Promise.withResolvers<Response>();
  const media = Promise.withResolvers<void>();
  t.mock.method(globalThis, "fetch", async (input: string) => {
    const path = new URL(input).pathname;
    if (path.endsWith("/equipment")) return Response.json({ equipped_items: [{ item: { id: 700002 } }] });
    if (path.endsWith("/statistics")) return stats.promise;
    if (path.endsWith("/specializations")) return Response.json({ active_specialization: { id: 258 } });
    if (path.startsWith("/data/wow/media/item/")) media.resolve();
    return Response.json({ id: 1, active_spec: { name: "Shadow" } });
  });
  const result = getBattleNetCharacterDetails("overlap", character, "en");
  await media.promise;
  stats.resolve(Response.json({}));
  assert.equal((await result).equipment.length, 1);
});
