"use client";
import { useEffect } from "react";

/** Do not enqueue a search. Cancel on tab hide, profile change, or leaving the picker. */
export function useAuctionCalibration(endpoint: string, selection: string | null) {
  useEffect(() => {
    if (!selection || typeof document === "undefined" || !globalThis.crypto?.randomUUID) return;
    let timer: ReturnType<typeof setTimeout>;
    let pending: { token: string; abort: AbortController } | undefined;
    function stop() {
      clearTimeout(timer);
      if (!pending) return;
      const { token, abort } = pending;
      pending = undefined;
      abort.abort();
      void fetch(endpoint, { method: "POST", cache: "no-store", keepalive: true,
        headers: { "Content-Type": "application/json" }, body: JSON.stringify({ cancelCalibration: token }) }).catch(() => {});
    }
    function schedule() {
      stop();
      if (document.visibilityState !== "visible") return;
      timer = setTimeout(() => {
        const token = crypto.randomUUID().replaceAll("-", "");
        const abort = new AbortController();
        pending = { token, abort };
        void fetch(endpoint, { method: "POST", cache: "no-store", signal: abort.signal,
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ...JSON.parse(selection!), precalibrate: token }) }).catch(() => {});
      }, 950);
    }
    schedule();
    document.addEventListener("visibilitychange", schedule);
    return () => { document.removeEventListener("visibilitychange", schedule); stop(); };
  }, [endpoint, selection]);
}
