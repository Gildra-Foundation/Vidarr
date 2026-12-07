"use client";

import Image from "next/image";
import { Package } from "lucide-react";
import { useState } from "react";

type Item = { itemId?: number; iconUrl?: string };
const blizzardIcon = /^https:\/\/render\.worldofwarcraft\.com\/(eu|us|kr|tw)\/icons\/56\/[\w-]+\.jpg$/i;

export function GearIcon({ item, size = 44 }: { item: Item; size?: number }) {
  const { itemId, iconUrl } = item;
  const src = iconUrl === "/assets/wow/icon-unverified.svg" ? undefined : iconUrl;
  // Resolve missing or stale media independently by item ID. Never retry a failed source in a loop.
  const lookup = itemId && itemId > 0 ? `/api/wow/transmog/icon?item=${itemId}` : undefined;
  const [failed, setFailed] = useState<string>();
  const url = src && failed !== src && (!lookup || failed !== lookup) ? src : lookup;
  if (!url || failed === url) return <Package aria-hidden="true" />;
  return <Image src={url} alt="" width={size} height={size} unoptimized={!blizzardIcon.test(url)}
    onError={() => setFailed(url)} />;
}
