import {foreverDropRates} from "@/lib/data/wow/foreverDropRates";
import { pickerRecord } from "@/lib/forever/database/picker";
import { foreverAuctionUrl } from "@/lib/env";
import { auth } from "@/auth";
import { foreverOwner,gearOwner } from "@/lib/wow/gear/owner";
import { randomBytes } from "node:crypto";
import { NextRequest, NextResponse } from "next/server";

export const dynamic = "force-dynamic";
const cookie = "forever_auction_owner";
const headers = { "Cache-Control": "private, no-store" };
const sizeLimit = 256 * 1024;
const failure = (error: string, status: number) => NextResponse.json({ error }, { status, headers });

async function handle(request: NextRequest) {
  const base = foreverAuctionUrl();
  if (!base) return failure("Unavailable", 404);
  const origin = request.headers.get("origin");
  const host = request.headers.get("x-forwarded-host") ?? request.headers.get("host");
  if (request.headers.get("sec-fetch-site") === "cross-site" || (origin && (!URL.canParse(origin) || new URL(origin).host !== host))) {
    return failure("Cross-site request blocked", 403);
  }
  const id = request.nextUrl.searchParams.get("id");
  if ((id !== null && !/^[a-f0-9]{32}$/.test(id)) || (request.method === "DELETE" && !id) || (request.method === "POST" && id)) {
    return failure("Invalid search ID", 400);
  }
  const account=gearOwner(await auth());
  const saved = request.cookies.get(cookie)?.value;
  const hasOwner = !!saved && /^[a-f0-9]{64}$/.test(saved);
  if (!account && !hasOwner && (id || request.method !== "GET")) return failure("Open the picker to start a browser session", 403);
  const owner = hasOwner ? saved : randomBytes(32).toString("hex");
  let body: string | undefined;
  if (request.method === "POST") {
    const reader = request.body?.getReader();
    if (!reader) return failure("Missing JSON", 400);
    const chunks: Uint8Array[] = [];
    let length = 0;
    for (;;) {
      const chunk = await reader.read();
      if (chunk.done) break;
      length += chunk.value.length;
      if (length > sizeLimit) {
        await reader.cancel();
        return failure("Maximum profile size is 256 KiB", 413);
      }
      chunks.push(chunk.value);
    }
    body = Buffer.concat(chunks).toString("utf8");
  }
  const path = id ? "/jobs/" + id : request.method === "GET" ? "/options" : "/jobs";
  try {
    const response = await fetch(base + path, { method: request.method, cache: "no-store",
      headers: { "Content-Type": "application/json", "X-Search-Owner": foreverOwner(account,owner) },
      body, signal: AbortSignal.timeout(45000) });
    const data = await response.json();
    if (response.ok && path==="/options") data.signedIn=!!account;
    if (response.ok && (data.state==="done" || (request.method==="GET" && data.state==="running" &&
        (data.bestDps?.changes?.length || data.bestValue?.changes?.length)))) {
      data.observedRates=foreverDropRates(data.bestDps?.changes??[],data.bestValue?.changes??[]);
      const ids = new Set<number>();
      for (const winner of [data.bestDps,data.bestValue]) {
        for (const change of winner?.changes??[]) {
          for (const item of [change.oldItem,change.item]) if (item?.id) ids.add(item.id);
        }
      }
      // A missing library record must not invalidate a finished simulation.
      data.records=Object.fromEntries(await Promise.all([...ids].map(async itemId=>
        [itemId,await pickerRecord(itemId).catch(()=>null)])));
    }
    const output = NextResponse.json(data, { status: response.status, headers });
    if (!account && !hasOwner) output.cookies.set(cookie, owner, { path: "/api/wow/forever/auction", httpOnly: true, secure: true,
      sameSite: "strict", maxAge: 7 * 86400 });
    return output;
  } catch {
    return failure("Auction service is temporarily unavailable", 503);
  }
}
export { handle as GET, handle as POST, handle as DELETE };
