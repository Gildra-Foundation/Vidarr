// Generated from app/(site)/wow/forever/auction/page.tsx by npm run routes:mirror — edit the English page.
import { foreverAuctionUrl } from "@/lib/env";
import { notFound } from "next/navigation";
import { ForeverFrame } from "@/components/wow/forever/ForeverFrame";
import { ForeverHero } from "@/components/wow/forever/shared";
import { ForeverPicker } from "@/components/wow/forever/ForeverPicker";
import { pairedAlternates } from "@/lib/seo/metadata";

const lang = "ru";
export const dynamic = "force-dynamic";
const title = { en: "Auction gear finder", ru: "Подбор экипировки с аукциона" }[lang];
export const metadata = { title, alternates: pairedAlternates(lang, "/wow/forever/auction"), robots: { index: false } };

export default function Page() {
  if (!foreverAuctionUrl()) notFound();
  return <ForeverFrame lang={lang} page="classes">
    <ForeverHero lang={lang} title={title} trail={[{ label: title }]} />
    <ForeverPicker lang={lang} />
  </ForeverFrame>;
}
