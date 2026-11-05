"use client";
import { useSyncExternalStore } from "react";
import { GearFarmPlanner } from "@/components/wow/audit/GearFarmPlanner";
const subscribe = () => () => {};
export function FarmPanels({ locale }: { locale: "ru" | "en" }) {
  const hydrated = useSyncExternalStore(subscribe, () => true, () => false);
  return <div data-farm-hydrated={String(hydrated)}><GearFarmPlanner characterSlug="eu--synthetic-farm--synthetic" snapshotKey="synthetic-farm" localePrefix={locale === "ru" ? "/ru" : ""} /></div>;
}
