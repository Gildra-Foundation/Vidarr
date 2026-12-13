"use client";

import { useState } from "react";
import { AtlasTabs } from "@gildra/atlas-ui/AtlasTabs";
import { Coins, Landmark } from "lucide-react";
import { MaterialPlaque } from "@/components/wow/shared/materialAtlas";
import { CHARACTERS_KIT } from "@/lib/wow/charactersKit";
import type { CharacterAuditSnapshot } from "@/lib/wow/characterAudit";
import type { GearSourceRequest } from "./CharacterEquipment";
import { AuctionGearOptimizer, type ProfileControls } from "./AuctionGearOptimizer";
import { GearFarmPlanner } from "./GearFarmPlanner";
import { characterUpgradesCopy } from "./characterUpgradesCopy";
import tools from "./characterTools.module.css";
import styles from "./characterUpgrades.module.css";

/** Both searches stay mounted so switching sources preserves progress and results. */
export function CharacterUpgrades({ snapshot, snapshotKey, localePrefix, plaqueClassName, request, profileControls }: {
  profileControls?: ProfileControls;
  request?: GearSourceRequest;
  snapshot: CharacterAuditSnapshot;
  snapshotKey: string;
  localePrefix: "" | "/ru";
  plaqueClassName?: string;
}) {
  const ru = localePrefix === "/ru";
  const c = characterUpgradesCopy(ru);
  const sourceKey = `wowarcana:gear-source:${snapshot.slug}`;
  const [source, setSource] = useState(() => {
    try { return sessionStorage.getItem(sourceKey) === "auction" ? "auction" : "loot"; }
    catch { return "loot"; }
  });
  const [handled, setHandled] = useState<GearSourceRequest>();
  if (request && request !== handled) {
    setHandled(request);
    setSource(request.source);
  }
  return <MaterialPlaque kit={CHARACTERS_KIT} className={plaqueClassName}>
    <div className={styles.finder}>
      <h3 className={tools.title}>{c.where}</h3>
      <AtlasTabs variant="segmented" className={styles.sources} label={c.where} value={source} onChange={id => {
        setSource(id);
        try { sessionStorage.setItem(sourceKey, id); } catch { /* Browsing without storage. */ }
      }} tabs={[
        { id: "loot", label: <><Landmark aria-hidden="true" />{c.loot}</>,
          content: <GearFarmPlanner request={request?.source === "loot" ? request : undefined} characterSlug={snapshot.slug} snapshotKey={snapshotKey} localePrefix={localePrefix} snapshot={snapshot} /> },
        { id: "auction", label: <><Coins aria-hidden="true" />{c.source.auction}</>,
          content: <AuctionGearOptimizer profileControls={profileControls} request={request?.source === "auction" ? request : undefined} characterSlug={snapshot.slug} snapshotKey={snapshotKey} specializationSlug={snapshot.specialization.slug} localePrefix={localePrefix} snapshot={snapshot} /> },
      ]} />
    </div>
  </MaterialPlaque>;
}
