"use client";
import { furybarFixture } from "../../lib/wow/characterAudit";
import { useState } from "react";
import { GearFarmPlanner } from "@/components/wow/audit/GearFarmPlanner";
export function FarmPanels({ locale }: { locale: "ru" | "en" }) {
  const [profileKey, setProfileKey] = useState("synthetic-farm");
  const [chest,setChest]=useState<{slot:"CHEST";source:"loot"}>();
  return <><button type="button" onClick={()=>setChest({slot:"CHEST",source:"loot"})}>Equip synthetic chest</button><button type="button" onClick={() => setProfileKey("synthetic-profile-changed")}>Change synthetic profile</button><GearFarmPlanner request={chest} snapshot={chest ? furybarFixture : undefined} characterSlug="eu--synthetic-farm--synthetic" snapshotKey={profileKey} localePrefix={locale === "ru" ? "/ru" : ""} /></>;
}
