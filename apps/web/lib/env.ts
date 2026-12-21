type Env = Record<string, string | undefined>;
export function apiInternalUrl(env: Env = process.env) {
  return (env.API_INTERNAL_URL?.trim() || "http://api:8080").replace(/\/+$/, "");
}

export function foreverAuctionUrl(env: Env = process.env): string {
  if (env.FOREVER_AUCTION_URL !== undefined) return env.FOREVER_AUCTION_URL.trim().replace(/\/+$/, "");
  return env.NODE_ENV === "production" && env.GILDRA_STAGING !== "1" && env.SITE_PUBLIC_ORIGIN === "https://wowarcana.com"
    ? "http://forever-auction:8192"
    : "";
}
