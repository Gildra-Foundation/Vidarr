"use client";

import { type CSSProperties, useEffect, useMemo, useRef, useState } from "react";
import { ArrowRight, Gem, PackageOpen, Sparkles } from "lucide-react";
import { materialIconFrameStyle, materialStyles } from "@/components/wow/shared/materialAtlas";
import { CHARACTERS_KIT } from "@/lib/wow/charactersKit";
import { itemQualityColors } from "@/lib/atlas/dataPalette";
import type { AuditGearQuality, CharacterAuditSnapshot } from "@/lib/wow/characterAudit";
import type { AuctionGearRecommendationGroup } from "@/lib/wow/auctionGearRecommendations";
import type { GearFarmResult } from "@/lib/wow/gearFarm/types";
import type { GearPlannerItemData } from "@/lib/wow/gearPlannerPresentation";
import { buildUpgradePlan, farmUpgradeSources, filterUpgradePlan, upgradeFilterCounts, upgradeSlotOrder, type UpgradeFilter, type UpgradeSlotType } from "@/lib/wow/upgradePlan";
import type { GearSourceRequest } from "./CharacterEquipment";
import { GearIcon } from "./GearIcon";
import { GearPlannerItem } from "./GearPlannerItem";
import { auctionFormats, formatGold } from "./auctionFormat";
import { characterUpgradesCopy, upgradeSlotName } from "./characterUpgradesCopy";
import tools from "./characterTools.module.css";
import styles from "./characterUpgrades.module.css";

const qualityIndex: Partial<Record<AuditGearQuality, keyof typeof itemQualityColors>> = {
  "Низкое качество": 0, "Обычный": 1, "Необычный": 2, "Редкий": 3, "Эпический": 4, "Легендарный": 5, "Артефакт": 6, "Наследуемый": 7,
};
const filters: UpgradeFilter[] = ["attention", "sources", "fixes", "all"];

type Props = {
  request?: GearSourceRequest;
  snapshot?: CharacterAuditSnapshot;
  farm?: GearFarmResult | null;
  auction?: readonly AuctionGearRecommendationGroup[] | null;
  objective?: "value" | "dps";
  selected: readonly UpgradeSlotType[];
  onChange: (next: UpgradeSlotType[]) => void;
  disabled: boolean;
  ru: boolean;
};

export function UpgradeOverview({ request, snapshot, farm, auction, objective, selected, onChange, disabled, ru }: Props) {
  const c = characterUpgradesCopy(ru);
  const [view, setView] = useState<{ request?: GearSourceRequest; filter: UpgradeFilter | "selected" }>({ filter: "all" });
  const filter = view.request === request ? view.filter : "all";
  const handled = useRef<GearSourceRequest | undefined>(undefined);
  useEffect(() => {
    if (!request || disabled || handled.current === request) return;
    handled.current = request;
    onChange([request.slot]);
  }, [request, disabled, onChange]);
  const plan = useMemo(() => buildUpgradePlan({
    gear: snapshot?.gear ?? [], averageItemLevel: snapshot?.character.itemLevel ?? 0, farm,
    // Groups lead with the best price per DPS. The full frontier also contains its highest DPS option.
    auction: auction?.map(group => {
      const best = objective === "value" ? group.best : group.alternatives.reduce((leader, item) =>
        (item.comparison?.deltaDps ?? 0) > (leader.comparison?.deltaDps ?? 0) ? item : leader, group.best);
      return { ...group, best, alternatives: [] };
    }),
  }), [snapshot, farm, auction, objective]);
  // An empty slot or a missing armory row must not hide a verified reward.
  const unplanned = useMemo(() => farmUpgradeSources(farm?.plan ? null : farm), [farm]);
  const counts = { ...upgradeFilterCounts(plan), selected: selected.length };
  const active = counts[filter] ? filter : "all";
  const bySlot = new Map(plan.map(row => [row.slotType, row]));
  // Keep empty combat slots selectable too (for example an empty off-hand).
  const slots = active === "selected" ? upgradeSlotOrder.filter(slot => selected.includes(slot))
    : active === "all" ? [...plan.map(row => row.slotType), ...upgradeSlotOrder.filter(slot => !bySlot.has(slot))]
    : filterUpgradePlan(plan, active).map(row => row.slotType);
  const locale = ru ? "ru" : "en";
  return <section className={styles.overview} aria-label={c.title} data-upgrade-overview>
    <div className={tools.head}>
      <h4 className={tools.title}>{c.title}</h4>
      <div className={styles.filters} role="group" aria-label={c.filters}>
        {filters.filter(id => id === "all" || counts[id] > 0).map(id => <button key={id} type="button" className={styles.filter}
          aria-pressed={active === id} onClick={() => setView({ request, filter: id })}>
          {c.filter[id]}<span>{id === "all" ? upgradeSlotOrder.length : counts[id]}</span>
        </button>)}
      </div>
    </div>
    <div className={styles.selection}>
      <button type="button" className={styles.filter} disabled={!selected.length}
        aria-pressed={active === "selected"}
        onClick={() => setView({ request, filter: active === "selected" ? "all" : "selected" })}>
        {ru ? "Выбранные" : "Selected"}<span>{selected.length} / {upgradeSlotOrder.length}</span>
      </button>
      <button type="button" className={tools.quiet} disabled={disabled} onClick={() => onChange([...upgradeSlotOrder])}>{ru ? "Выбрать все" : "Select all"}</button>
      <button type="button" className={tools.quiet} disabled={disabled || !selected.length} onClick={() => { if (active === "selected") setView({ request, filter: "all" }); onChange([]); }}>{ru ? "Снять выбор" : "Clear selection"}</button>
    </div>
    <ol className={styles.slots}>
      {slots.map(slot => {
        const row = bySlot.get(slot), item = row?.item;
        const checked = selected.includes(slot);
        const planned = farm?.plan?.items.find(entry => entry.target.slotType === slot);
        const best = !checked ? null : farm?.plan ? planned && {
          currentItem: planned.target.currentItem, item: planned.target, place: planned.target.source,
          encounter: undefined, priceCopper: planned.priceCopper, deltaDps: planned.target.deltaDps ?? 0,
        } : row?.best ?? unplanned.get(slot)?.[0];
        const index = item && qualityIndex[item.details.quality];
        const tone = row && row.gap >= 8 ? "critical" : row && row.gap >= 1 ? "behind" : undefined;
        const name = upgradeSlotName(slot, ru);
        const checkbox = <input type="checkbox" name="selectedSlots" value={slot} checked={checked} disabled={disabled} aria-label={name}
          onChange={() => {
            if (active === "selected" && selected.length === 1) setView({ request, filter: "all" });
            onChange(upgradeSlotOrder.filter(key => key === slot ? !checked : selected.includes(key)));
          }} />;
        return <li key={slot} className={styles.row} data-upgrade-slot={slot} data-tone={tone} data-selected={checked} data-replacement={best ? true : undefined}>
          {best ? <>
            <label className={styles.slotLabel}>{checkbox}<span>{name}</span></label>
            <div className={styles.swap}>
              {item || best.currentItem ? <GearPlannerItem item={best.currentItem ?? equippedItem(item!, index)} locale={locale} compact />
                : <PackageOpen aria-label={ru ? "Пусто" : "Empty"} />}
              <ArrowRight aria-hidden="true" />
              <GearPlannerItem item={{ ...best.item, source: best.priceCopper !== undefined ? formatGold(best.priceCopper, locale)
                : [best.place, best.encounter].filter(Boolean).join(" · ") }} locale={locale} compact />
              <strong className={styles.gain}>{planned && planned.target.verification !== "simulated" ? (ru ? "В комплекте" : "In set") : `${auctionFormats[locale].signed.format(best.deltaDps)} DPS`}</strong>
            </div>
          </> : <label className={styles.choice}>
            {checkbox}
            <span className={`${materialStyles.iconFrame} ${styles.icon}`} style={materialIconFrameStyle(CHARACTERS_KIT, 44)}>
              {item ? <GearIcon item={item} /> : <PackageOpen aria-hidden="true" />}
            </span>
            <span className={styles.identity} style={index === undefined ? undefined : { "--item-quality": itemQualityColors[index].text } as CSSProperties}>
              <span className={styles.meta}>
                <small>{name}</small>
                {row?.missingEnchant ? <span className={styles.fix}><Sparkles aria-hidden="true" />{c.noEnchant}</span> : null}
                {row?.emptySockets ? <span className={styles.fix}><Gem aria-hidden="true" />{row.emptySockets > 1 ? c.emptySockets(row.emptySockets) : c.emptySocket}</span> : null}
              </span>
              <b>{item?.name ?? (ru ? "Пусто" : "Empty")}</b>
            </span>
            {item && row ? <span className={styles.level}>
              <strong>{item.itemLevel}</strong>
              {row.gap !== 0 ? <small aria-label={row.gap > 0 ? c.behind(row.gap) : c.ahead(-row.gap)}>{row.gap > 0 ? `−${row.gap}` : `+${-row.gap}`}</small> : null}
            </span> : null}
          </label>}
        </li>;
      })}
    </ol>
  </section>;
}

// An older search can lack the equipped item's presentation. Use only facts from this character.
function equippedItem(item: CharacterAuditSnapshot["gear"][number], quality?: number): GearPlannerItemData {
  const d = item.details;
  return { itemId: item.itemId ?? 0, name: item.name, iconUrl: item.iconUrl, quality, itemLevel: item.itemLevel,
    statLines: [d.armor, d.primary, d.stamina, d.weapon?.damage, d.weapon?.dps, ...d.secondaries.map(stat => `${stat.value} ${stat.label}`)].filter((line): line is string => Boolean(line)),
    effects: [d.enchant?.active && d.enchant.name, ...(d.sockets?.map(socket => socket.filled && socket.gem) ?? [])].filter((effect): effect is string => Boolean(effect)) };
}
