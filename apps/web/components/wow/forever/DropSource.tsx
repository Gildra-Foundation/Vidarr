import type { ComponentProps } from "react";

/** Preserve published percentages and attribution without sending players to Wowhead. */
export function DropSource({ href, ...props }: Pick<ComponentProps<"span">, "className" | "children" | "aria-label"> & { href: string }) {
  const host = URL.canParse(href) ? new URL(href).hostname : "";
  if (!host || /(^|\.)wowhead\.com$/i.test(host)) return <span {...props} />;
  return <a {...props} href={href} target="_blank" rel="noreferrer" />;
}
