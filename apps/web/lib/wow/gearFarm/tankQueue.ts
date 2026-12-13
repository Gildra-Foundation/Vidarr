import { awaitWorkerAdmission } from "../workerAdmission";

// The worker advertises capacity for the whole engine, not for each search.
// Keep queued requests in the web process so a slow fight cannot exhaust the
// worker's five-second admission window for another character.
type Waiter = { capacity: 1 | 2; start: () => void };
const waiting = new Set<Waiter>();
let active = 0;

function drain() {
  for (const waiter of waiting) {
    if (active >= waiter.capacity) break;
    waiting.delete(waiter);
    active++;
    waiter.start();
  }
}

function acquire(capacity: 1 | 2, signal: AbortSignal) {
  signal.throwIfAborted();
  return new Promise<void>((resolve, reject) => {
    const waiter = { capacity, start() {
      signal.removeEventListener("abort", cancel);
      resolve();
    } };
    function cancel() {
      waiting.delete(waiter);
      reject(signal.reason);
      drain();
    }
    signal.addEventListener("abort", cancel, { once: true });
    waiting.add(waiter);
    drain();
  });
}

export class TankWorkerBusy extends Error {
  constructor() { super("simulation_busy"); }
}

export async function fetchTankSample(url: string, capacity: 1 | 2, caller: AbortSignal,
  request: { body: string; headers: Record<string, string> }) {
  await acquire(capacity, caller);
  try {
    caller.throwIfAborted();
    const signal = AbortSignal.any([caller, AbortSignal.timeout(50_000)]);
    const send = () => fetch(url, { ...request, method: "POST", cache: "no-store", signal });
    const response = await awaitWorkerAdmission(send, signal);
    if (response.status === 503 && response.headers.get("Retry-After") === "1") {
      await response.body?.cancel().catch(() => {});
      throw new TankWorkerBusy();
    }
    return response;
  } finally {
    active--;
    drain();
  }
}
