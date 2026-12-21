# Public gear-planner deployed-perf

Checked 2026-11-16T17:57:23.696Z. 8/8 anonymous UI route checks passed.

EN/RU at 390/1440 pixels. Direct character upgrade links return signed-out visitors to the Battle.net connection page. No account session was imported, no account ownership is asserted, and all browser requests other than GET/HEAD were blocked.

The actual planner is the owned character page's Upgrades tab: `/wow/characters/player` (RU prefix `/ru`).

API checks:

- GET /api/auth/session: 200
- GET /api/wow/gear-farm-plans: 401 (session_expired)
- GET /api/wow/auction-gear-plans: 401 (session_expired)
- GET /api/wow/auction-shopping-list: 405
- GET /api/wow/gear-farm-plans (cross-site): 403

Authenticated selection, simulation, recovery and shopping checks remain unverified until an approved signed-in browser is available.

Performance release reported by the deployment coordinator: `c2f892d0b2e265d44014dc53851ad7f163ac09af`. Public API statuses match the earlier deployed check. Browser checks recorded 0 page errors, 0 failed same-origin resources, 0 broken images, and maximum horizontal overflow 0 pixels. These anonymous checks do not measure authenticated auction-search speed.
