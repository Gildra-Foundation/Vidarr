# Production gear-planner verification

Post-deployment checks passed: **8/8** anonymous UI checks, English/Russian at 390 and 1440 pixels. Route status, sign-in behavior, panel visibility, keyboard focus and layout checks match the baseline. No page errors, failed GET resources, broken images or horizontal overflow were observed.

| Read-only check | Before | After |
| --- | --- | --- |
| Account character page and direct upgrades link | 200, signed-out connection page | Unchanged |
| Farm planner API | 401, private/no-store | Unchanged |
| Auction planner API | 401, private/no-store | Unchanged |
| Cross-site farm API request | 403 | Unchanged |
| Shopping-list API GET | 404 | **405**, expected for the new POST-only route |

Fresh anonymous browser contexts were used. No authentication was fabricated or imported, and no production calculation was started. The deployer reported source revision `37f3cfbea1ea7374b9d0b8efef11e8b8cdb76e86`.

The user can now verify actual gear selection in the signed-in character's **Upgrades / Улучшения** tab. Authenticated calculations, ownership and account-specific recommendations are not claimed by this public smoke check.
