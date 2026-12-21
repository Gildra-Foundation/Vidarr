import { setTimeout as delay } from "node:timers/promises";

// Only an explicit admission refusal guarantees the engine never ran the job.
// All attempts share the caller's original deadline and identical request.
export async function awaitWorkerAdmission(send: () => Promise<Response>, signal: AbortSignal) {
  for (let attempt = 0; ; attempt++) {
    signal.throwIfAborted();
    const response = await send();
    if (response.status !== 503 || response.headers.get("Retry-After") !== "1" || attempt >= 2) return response;
    await response.body?.cancel().catch(() => {});
    await delay(1000 * (attempt + 1), undefined, { signal });
  }
}
