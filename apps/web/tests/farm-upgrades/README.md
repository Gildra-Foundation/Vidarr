# Confirmed farming upgrades

Run from `apps/web` with Node 22+ and installed workspace dependencies:

```sh
node --experimental-strip-types --import ./tests/auction/resolve.mjs scripts/test-gear-farm.mjs
node --experimental-strip-types --import ./tests/auction/resolve.mjs scripts/test-gear-farm-reward-generation.mjs
node --experimental-strip-types --import ./tests/auction/resolve.mjs scripts/test-gear-farm-upgrades.mjs
node --experimental-strip-types --import ./tests/auction/resolve.mjs scripts/test-gear-farm-endgame.mjs
node --experimental-vm-modules tests/farm-upgrades/api-contract.mjs
```

The upgrade regression covers proc-only trinkets, explicit vs missing stat data,
30 exact rewards including a lower-ilvl winner beyond the former 24-item cap,
uncertainty, invalid measurements, access, partial search and unchanged coverage.
All item/source facts in that regression are synthetic.

For real offline effect measurements, first run `scripts/test-auction-item-effects.mjs`
with `GILDRA_ITEM_EFFECTS_SIMC` pointing to its pinned native binary and
`GILDRA_ITEM_EFFECTS_OUTPUT` pointing to an output JSON file. Pass that file as
`GILDRA_FARM_EFFECTS_REPORT` to `test-gear-farm-upgrades.mjs` to check the farm
confirmation logic against the measured passive/on-use effect differences.
The public reference profile and artificial stat-only controls do not prove
these items are obtainable farm rewards for any account.

From the repository root, run the actual UI in a generated loopback Next harness:

```sh
FARM_UI_FONT_DIR=/path/to/actual-inter-alegreya-bundle \
PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/path/to/chrome-headless-shell \
node apps/web/tests/farm-upgrades/run.mjs
```

The font bundle contains `manifest.json` and its referenced font files, as used
by the auction UI harness. Optional `FARM_UI_PORT` defaults to 58127. The harness
refuses an occupied port, binds only 127.0.0.1, mocks every farm API response and
stops its own server after testing. Artifacts remain in `.artifacts/farm-upgrades`.
The 20 cases cover RU/EN at 390/1440, confirmed/empty/partial results, progress,
keyboard activation, cancellation, errors, screenshots, no page errors/overflow.
The added cases verify M+ key submission/reset and distinct labels for all four raid difficulties.
No account, Blizzard or production simulation requests are made.

Endgame source verification is conservative: seasonal M+ end-of-run rewards
(+2 through +10) and ordinary raid drops use separate difficulty contexts and
source bonus trees. Vault rewards, later upgrades, rare bonus branches and
unsupported socket/conversion branches are not inferred. A bounded metadata
budget is shared across activities; incomplete coverage remains visible.

The endgame regression checks all four raid contexts, key ranks, source guards
and fair probing. It also checks the narrow modern-reference bridge: a Blizzard
base item at ilvl 219 can be verified against a native base at 48 only when the
exact client squish curve and independent allocation budgets explain both sets
of stats. Actual reward metadata and simulation inputs remain unchanged.
