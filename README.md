# Vidarr · Gear Picker

Vidarr runs Gildra’s World of Warcraft gear picker on your machine. Import a character, select gear slots, set a budget and compare upgrades using local combat simulations. You can edit the UI, scoring rules or rotations and test them without deploying Gildra.

[Quick start](#quick-start) · [Data sources](#data-sources) · [Development](#development) · [Tests](#tests) · [Benchmarks](#benchmarks-and-history) · [License](#license)

| | Retail | Forever |
| --- | --- | --- |
| Character | Public Battle.net profile or exported Vidarr JSON | WoWSims JSON profile |
| Gear sources | Connected-realm auctions, dungeons and raids | Bags, bank, EU Normal auctions and loot |
| Simulation | Patched SimulationCraft builds | WoWSims Forever and ForeverSims |
| First useful run | Compare one slot on a DPS specialization | Compare loot with an imported profile, no Blizzard keys required |

The local app uses the original [Retail](apps/web/components/wow/audit/CharacterUpgrades.tsx) and [Forever](apps/web/components/wow/forever/ForeverPicker.tsx) forms. A local session replaces site login. You do not need a Next.js server, a Gildra account or the website database.

## Quick start

Use **Linux x86-64** with Node.js 22.18+, npm, Python 3.11+, Go 1.27 with automatic toolchain selection, Rust and Cargo, Git, Make, g++ and system development headers. The first build downloads pinned sources and compiles the simulators. Allow time for the C++ builds.

```sh
git clone https://github.com/Gildra-Foundation/Vidarr.git
cd Vidarr
npm ci
npm run setup
npm run dev
```

Open [Retail](http://127.0.0.1:4173/#retail) or [Forever](http://127.0.0.1:4173/#forever). For live imports and auctions, configure [Blizzard access](#live-blizzard-data) and restart the server.

**To build just one edition**, replace `npm run setup` with `npm run setup -- retail` or `npm run setup -- forever`. Set `JOBS=2` before the setup command to limit parallel Make jobs. The [setup script](local/setup.sh) also supports `core` for the Go worker and native Rust library.

### First comparison

- **Retail** — Enter the region, realm slug and character name, or load an exported character JSON file. Select a DPS specialization for auction searches, choose one slot and enter a gold budget. Run the search and compare the suggested set with your equipped baseline.
- **Forever** — Import a WoWSims JSON profile. Start with loot, or select an auction house if you have live prices. Check the fight settings and rotation before comparing sets.

For a reproducible comparison, keep the profile, rotation, encounter settings, budget and market snapshot fixed. Check coverage and uncertainty before treating a small DPS gain as an upgrade. A completed search can still have missing item data.

## Data sources

Create a private `.env.local` in the repository root. Restart the server after changing it. The app binds to `127.0.0.1:4173` by default. Change `PORT` to use another port. Keep the service private and single-user. Never publish `.env.local` or `.artifacts/`, which can contain profiles, cached markets and local job history.

### Live Blizzard data

Choose **one** authentication method.

- **Your own Blizzard application** — Set both variables below. The local server obtains an application token using the client credentials flow.
- **Gildra development host** — Set only `VIDARR_GILDRA_DEV=1` for authentication. This requires Docker access to the running `wowarcana-dev-forever-market-1` container. The [local token provider](local/gildra-dev.mjs) renews a temporary token while the application secret stays in the container. Requests count against Gildra’s API quota.

```dotenv
BATTLENET_CLIENT_ID=
BATTLENET_CLIENT_SECRET=
```

Remove any file overrides below to use live inputs. Retail dungeon and raid data also depend on current Raidbots and Blizzard sources.

### Saved inputs

You can replay a market without downloading fresh prices. The following paths are examples for files you supply. Set only the variables you need.

```dotenv
VIDARR_CHARACTER=.artifacts/character.json
VIDARR_MARKET=.artifacts/retail-market.json.gz
VIDARR_FOREVER_MARKET=.artifacts/forever-market.json.gz
VIDARR_HOUSE=111
VIDARR_FACTION=1
```

| Input | Expected content |
| --- | --- |
| `VIDARR_CHARACTER` | Export a Retail character from the import form. The JSON contains `region` and an `armory` [Battle.net snapshot](apps/web/lib/wow/battleNetCharacterDetails.ts). A plain `/simc` string will not work. |
| `VIDARR_MARKET` | Blizzard connected-realm response with `auctions` and optional `commodities` for material prices. |
| `VIDARR_FOREVER_MARKET` | JSON with `auctions` and, for enhancements, `commodities`. Set the matching house ID and faction (1 Alliance, 2 Horde, 3 neutral). |

**Saved prices can be stale.** File mode uses a local scenario clock for validation. The timestamp shown in the app cannot establish the age of the original listings. Combat simulations still run locally.

The bundled catalog contains 4,550 item summaries, 469 loot entries and reference values for 1,213 items. These sets overlap. [Journal tables](apps/web/data/wow/gear-farm-rewards.json) map items to encounters. To extend coverage, set `VIDARR_CATALOG` to a gzipped JSON array of `[summary, entity]` pairs or point `VIDARR_CATALOG_URL` at a compatible service providing `/v1/game` routes.

## Development

`npm run dev` watches source files. Refresh the browser after the UI rebuilds. Server edits restart the worker and may interrupt a search. Use `npm start` for a single build without watching.

| What you want to change | Start here |
| --- | --- |
| Forms and results | [Retail optimizer](apps/web/components/wow/audit/AuctionGearOptimizer.tsx) · [Farm planner](apps/web/components/wow/audit/GearFarmPlanner.tsx) · [Forever picker](apps/web/components/wow/forever/ForeverPicker.tsx) |
| Import and local API | [Inputs](local/inputs.ts) · [Server](local/server.mjs) · [Routes](apps/web/app/api/wow) · [Inventory addon](addons/WowArcanaForever) |
| Search, pricing and ranking | [Rust core](packages/gear-core/README.md) · [Retail](packages/gear-core/retail.rs) · [Forever](packages/gear-core/forever.rs) · [DPS uncertainty](packages/gear-core/fights.rs) |
| Retail search | [Planner](apps/web/lib/wow/auctionGearPlanner.ts) · [Market runner](apps/web/lib/wow/auctionGearRunner.ts) · [Loot](apps/web/lib/wow/gearFarm) |
| Forever search | [Queue](scripts/forever-auction/market_jobs.py) · [Search](scripts/forever-auction/market_search.py) · [Native adapter](scripts/forever-auction/gear_core.py) |
| Combat and rotations | [Editor](apps/web/components/wow/shared/combat) · [Profiles](apps/web/lib/wow/gear/combatStore.ts) · [Replay](apps/web/lib/wow/gear/rotationReplay.ts) |
| Simulator integration | [Go worker](backend/internal/rotationlab) · [SimulationCraft patches](infra/simc) · [WoWSims](scripts/forever-auction/reference) · [ForeverSims](scripts/forever-auction/score.rs) |

### Rebuild the engines

Stop the server and run `npm run setup -- core` after Go or native Rust changes. To reuse existing patched SimulationCraft builds, set `SIMC_BINARY`, `SIMC_ROLE_BINARY` and `SIMC_PROFILE_DIR` in `.env.local`. The profile directory must contain `MID2_Warrior_Fury.simc`.

Retail also uses the checked-in WebAssembly module. Rebuild it after changing the Rust implementation and restart the server.

```sh
rustup target add wasm32-unknown-unknown
RUSTFLAGS="--remap-path-prefix=${CARGO_HOME:-$HOME/.cargo}=/cargo --remap-path-prefix=$PWD=/vidarr" sh packages/gear-core/build.sh "$PWD/standalone" wasm
```

## Tests

Start with `npm run test:local`. It builds the UI and routes and starts an isolated server with temporary storage. When WoWSims is installed, it also imports a mage profile and runs fights without Blizzard credentials.

| Command | Coverage |
| --- | --- |
| `npm test` | Native and WebAssembly builds, Rust, Python and auction regressions. Requires the Rust target above. |
| `npm run test:rotations` | Combat, rotation, replay and uncertainty tests |
| `python3 -B -m unittest discover -s scripts/auction-combat -q` | Combat experiments |
| `(cd backend && go test ./...)` | Go worker and backend packages |
| `sh packages/gear-core/check.sh --reliability` | Core tests plus job recovery and queue checks |

To run the planner suites against a persistent local build, use the following commands from the repository root.

```sh
sh packages/gear-core/build.sh "$PWD/.artifacts/gear"
export GILDRA_GEAR_LIBRARY="$PWD/.artifacts/gear/libgear.so"
export GILDRA_GEAR_WASM="$PWD/.artifacts/gear/gear.wasm"
npm run test:gear-planner -w @gildra/web
```

Known upstream discrepancy — the [farm source test](apps/web/scripts/test-farm-frequency.mjs#L63) expects the English name “Lyn the Ignored” in the Russian UI, while the dictionary supplies a translation.

## Benchmarks and history

- **Performance** — [Rust benchmarks](packages/gear-core/benchmarks) · [Forever runs](scripts/forever-auction/benchmarks) · [Retail runs](apps/web/tests/auction/performance) · [UI measurements](docs/performance)
- **Validation** — [Rust migration](docs/reports/rust-gear/2026-12-20.md) · [Combat reports](docs/reports/auction-combat) · [Forever accuracy](docs/forever) · [Archived results](reports/README.md)
- **Engineering** — [Engine plan](docs/gildra-engine) · [Rotation measurements](docs/gildra-engine/2026-12-21-rotations.md) · [Release history](docs/gear-releases.md)
- **Provenance** — [Gildra source revision](https://github.com/Gildra-Foundation/Gildra/tree/f65e491d19790a21199a5501722d1d8be1df0347) · [Source audit](reports/source-audit.md) · [Branch comparison](reports/history/README.md) · [Historical sources](https://github.com/Gildra-Foundation/Vidarr/tree/history/gear-picker)

Some engineering reports and historical documents are in Russian.

## License

**New original contributions are source-available for noncommercial use only.** The [Vidarr Noncommercial Share-Alike License 1.0](LICENSE) requires attribution and free access to corresponding source when you distribute covered versions or let others use them over a network. Commercial use of covered material requires separate written permission from the relevant copyright holders.

Earlier MIT and AGPL grants remain in effect. The implementation published before this change remains available under its earlier terms. See [NOTICE](NOTICE) for specific revisions, third-party licenses and Blizzard asset exclusions.
