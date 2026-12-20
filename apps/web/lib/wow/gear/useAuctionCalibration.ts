"use client";
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { activeCalibration, confirmSavedHouse, foreverEndpoint } from "./characterCalibration";

type Selection = string | null | undefined;
export const CalibrationPicker = createContext<((selection: Selection) => void) | null>(null);

// The character page owns the request even while its lazy picker mounts.
// Keep exactly one timer and token when both select the same encounter.
export function useCharacterCalibration(endpoint: string, profile: string | null, scope: string) {
  const [picker, setPicker] = useState<{scope: string; selection: Selection}>();
  const select = useCallback((selection: Selection) => setPicker({scope, selection}), [scope]);
  usePreparation(endpoint, activeCalibration(profile, picker?.scope === scope ? picker.selection : undefined), scope);
  return select;
}

export function useAuctionCalibration(endpoint: string, selection: Selection) {
  const select = useContext(CalibrationPicker);
  useEffect(() => {
    if (!select) return;
    select(selection);
    return () => select(undefined);
  }, [select, selection]);
  // The standalone auction page has no character-page provider.
  usePreparation(endpoint, select ? null : selection, "");
}

function usePreparation(endpoint: string, selection: Selection, scope: string) {
  useEffect(() => {
    if (!selection || typeof document === "undefined" || !globalThis.crypto?.randomUUID) return;
    let timer: ReturnType<typeof setTimeout>;
    let pending: { token: string; abort: AbortController; sent: boolean } | undefined;
    function stop() {
      clearTimeout(timer);
      if (!pending) return;
      const { token, abort, sent } = pending;
      pending = undefined;
      abort.abort();
      if (!sent) return;
      void fetch(endpoint, { method: "POST", cache: "no-store", keepalive: true,
        headers: { "Content-Type": "application/json" }, body: JSON.stringify({ cancelCalibration: token }) }).catch(() => {});
    }
    function schedule() {
      stop();
      if (document.visibilityState !== "visible") return;
      timer = setTimeout(() => { void start().catch(() => {}); }, 950);
    }
    async function start() {
      if (!selection || document.visibilityState !== "visible") return;
      const token = crypto.randomUUID().replaceAll("-", "");
      const abort = new AbortController();
      const request = { token, abort, sent: false };
      pending = request;
      const body = JSON.parse(selection);
      if (scope && endpoint === foreverEndpoint && body.profile) {
        const response = await fetch(endpoint, {cache:"no-store", signal:abort.signal});
        if (!response.ok) return;
        const house = confirmSavedHouse(body,await response.json());
        if (!house || abort.signal.aborted) return;
        body.house = house;
      }
      request.sent = true;
      const response = await fetch(endpoint, { method: "POST", cache: "no-store", signal: abort.signal,
        headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ...body, precalibrate: token }) });
      // Retail answers on completion. Forever acknowledges a continuing lease.
      const data = await response.json();
      if (pending === request && !data.preparing) pending = undefined;
    }
    schedule();
    document.addEventListener("visibilitychange", schedule);
    return () => { document.removeEventListener("visibilitychange", schedule); stop(); };
  }, [endpoint, selection, scope]);
}
