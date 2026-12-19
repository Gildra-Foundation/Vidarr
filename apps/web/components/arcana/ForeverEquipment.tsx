"use client";

import { lazy, Suspense } from "react";
import { Search, Shield } from "lucide-react";
import { AtlasTooltip } from "@gildra/atlas-ui/AtlasTooltip";
import type { Hero } from "@/lib/arcana/model";
import { ForeverGear } from "./Gear";
import { Skeleton } from "./Skeleton";
import s from "./foreverTools.module.css";

const Finder = lazy(async () => ({ default: (await import("../wow/forever/ForeverPicker")).PickerForm }));

export function ForeverEquipment({ hero, ru, finder }: { hero: Hero; ru: boolean; finder: boolean }) {
  return <div className={s.tools}>
    <nav className={s.switcher} data-finder={finder} aria-label={ru ? "Экипировка" : "Gear"}>
      <AtlasTooltip content={ru ? "Надетые предметы и модель героя" : "Equipped items and character model"}>
        <a href="#gear" aria-current={!finder ? "page" : undefined}><Shield size={17} aria-hidden />{ru ? "Инвентарь" : "Inventory"}</a>
      </AtlasTooltip>
      <AtlasTooltip content={ru ? "Аукцион, подземелья и рейды" : "Auction house, dungeons and raids"}>
        <a href="#upgrades" aria-current={finder ? "page" : undefined}><Search size={17} aria-hidden />{ru ? "Подбор вещей" : "Gear finder"}</a>
      </AtlasTooltip>
    </nav>
    {finder ? <section className={s.surface} data-arcana-finder={hero.id}>
      <h3>{hero.name} · {hero.realm}</h3>
      <Suspense fallback={<Skeleton variant="gear" ru={ru} />}>
        <Finder key={hero.id} lang={ru ? "ru" : "en"} hero={hero} dungeon={null} />
      </Suspense>
    </section> : <ForeverGear hero={hero} ru={ru} />}
  </div>;
}
