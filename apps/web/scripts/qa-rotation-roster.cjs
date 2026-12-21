// Test-only Next preload. Never supply real player credentials or forward a private roster.
if (
  process.env.QA_ROSTER &&
  process.env.SITE_PUBLIC_ORIGIN === "http://127.0.0.1:3281"
) {
  const upstream = globalThis.fetch;
  globalThis.fetch = async (input, init) => {
    const u = new URL(input.url || input);
    const headers = new Headers(init?.headers || input.headers);
    if (
      u.origin === "https://eu.api.blizzard.com" &&
      headers.get("Authorization") === "Bearer " + process.env.QA_ROSTER
    ) {
      headers.set("Authorization", "Bearer " + process.env.QA_APP);
      if (u.pathname === "/profile/user/wow") {
        const p = await (
          await upstream(
            "https://eu.api.blizzard.com/profile/wow/character/eversong/" +
              encodeURIComponent("элкардия") +
              "?namespace=profile-eu&locale=en_GB",
            { headers, redirect: "error" },
          )
        ).json();
        return Response.json({
          wow_accounts: [
            {
              id: 1,
              characters: [
                {
                  ...p,
                  playable_class: p.character_class,
                  playable_race: p.race,
                },
              ],
            },
          ],
        });
      }
      if (
        u.pathname.startsWith("/data/wow/") ||
        decodeURIComponent(u.pathname).startsWith(
          "/profile/wow/character/eversong/элкардия",
        )
      )
        return upstream(input, { ...init, headers, redirect: "error" });
      throw Error("non-public fixture request");
    }
    return upstream(input, init);
  };
}
