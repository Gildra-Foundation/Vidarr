// routes:mirror — app/ru twin is generated from this page (npm run routes:mirror).
import { foreverAuctionUrl } from "@/lib/env";
import { notFound } from "next/navigation";
import { ForeverFrame } from "@/components/wow/forever/ForeverFrame";
import { ForeverHero } from "@/components/wow/forever/shared";
import { ForeverPicker } from "@/components/wow/forever/ForeverPicker";
import { pairedAlternates } from "@/lib/seo/metadata";

const lang = "en";
export const dynamic = "force-dynamic";
const title = { en: "Gear finder", ru: "Подбор экипировки" }[lang];
export const metadata = { title, alternates: pairedAlternates(lang, "/wow/forever/auction"), robots: { index: false } };

export default function Page() {
  if (!foreverAuctionUrl()) notFound();
  return <ForeverFrame lang={lang} page="classes">
    <ForeverHero lang={lang} title={title} />
    <ForeverPicker lang={lang} />
  </ForeverFrame>;
}
