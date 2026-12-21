# Public gear-planner deployed-quick

Checked 2026-11-16T18:45:00.113Z. 8/8 anonymous UI route checks passed.

EN/RU at 390/1440 pixels. Direct character upgrade links return signed-out visitors to the Battle.net connection page. No account session was imported, no account ownership is asserted, and all browser requests other than GET/HEAD were blocked.

The actual planner is the owned character page's Upgrades tab: `/wow/characters/player` (RU prefix `/ru`).

API checks:

- GET /api/auth/session: 200
- GET /api/wow/gear-farm-plans: 401 (session_expired)
- GET /api/wow/auction-gear-plans: 401 (session_expired)
- GET /api/wow/auction-shopping-list: 405
- GET /api/wow/gear-farm-plans (cross-site): 403

Authenticated selection, simulation, recovery and shopping checks remain unverified until an approved signed-in browser is available.

All 13 public checks passed (8 UI + 5 API). Route redirects and API status codes match the previous public deployment check at 2026-11-16T17:57:23.696Z. No page errors or failed same-origin resources were observed. GET on the shopping route correctly returns 405 because it accepts POST.

Reported deployed revision: `b38b679f8bae9e60858490c8f0ba4a15d381265e`; release identity comes from the deployment agent, not the anonymous page. See [comparison details](comparison.json).
