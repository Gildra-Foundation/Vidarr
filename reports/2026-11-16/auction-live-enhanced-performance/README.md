# Public-market native benchmark and socket contract audit

All market/profile inputs are public Blizzard snapshots captured by the parent agent using application credentials. The harness does not read player sessions, account records, or application secrets. Product changes in this subtask are limited to native socket metadata normalization, its client guard and direct regression tests; no production services were changed.

## Reproducible basis

- EU Eversong, connected realm1925; market source `2026-11-18T21:23:38Z`.
- 21,221 realm auction rows (3,773,353 uncompressed bytes), 227,799 commodity rows (21,489,452 bytes). See `payload-sizes.json`.
- Public character **Рывоквкабину**, Fury, level90, unmodified equipment and talents (`public-snapshot/alternate/0`). Fight120s, one target, native APL,750 iterations, deterministic single-thread SimC requests.
- SimC `1210-01 · 18428cd`, revision `18428cd3902412abc8ee274d19567d603e674e66`. Binary and public MID2 profiles are under `native/`; the Go workers are built locally.
- Replay valuation epoch `2026-11-18T21:58:30Z` plus elapsed monotonic time. Both versions use identical original auction/commodity prices and original source timestamps; no stale prices are relabelled as newly observed market prices.
- `public-snapshot-integrity.json` records captured file hashes. `sources/manifest.json` and each version directory record frozen optimizer/stage/iterator sources. BEFORE source revision was `30280ff234453a8d8f61ec9c75b14302deff7693`.

These standalone runs measure the complete exact enhancement traversal of a prepared, verified slot/budget domain. They are not frontend/API end-to-end timings. The independent `discovery-audit/` captures run unmodified discovery from the full market and confirm the same original shoulder/ring option objects; another agent owns full job/API measurements.

## Completed native runs

| Scope | Physical options + keep | Native calls | Native calls with bought enhancements | Wall time |
|---|---:|---:|---:|---:|
| SHOULDER,500g BEFORE |6+1|11|9 real enchants|33.689s|
| SHOULDER,500g AFTER |6+1|11|9 real enchants|32.338s|
| FINGER_1,500g BEFORE (old socket contract) |158+1|3|0|8.561s|
| FINGER_1,500g AFTER (old socket contract) |158+1|3|0|8.766s|
| NECK,100g, corrected socket contract v3 |38+1|58|53 real gem insertions|215.504s*|

Every row finished `complete=true`. Both shoulder versions have byte-equivalent semantic results and identical native request/measurement order. The old ring runs also have identical economics and native measurements; only the timestamp attached to the zero-purchase retained configuration differs. See `parity.json`.

The shoulder speed difference is mostly native runtime variation; a single pair does not establish an application speedup. The old ring run is a useful completed control, but **not a positive gem benchmark**.

The v3 NECK run evaluates the full fixed100g domain after ordinary eligibility/reference checks:49 physical raw lots,20 item IDs,38 admissible options, including four real socketed offers. No quality/item-level/price-ranked shortlist was applied. It finished39 equipment sets in23 resumable turns, with28.69ms checkpoint serialization/write time. The existing equipped neck remained the best measured configuration at180267.2304 DPS; recommending no purchase is the correct result for this strong public character.

`neck100-v3-serial.json` contains all58 actual native measurements and gear changes. `neck100-v3-gem-costs.json` maps all53 gem measurements to exact affordable physical auctions and commodity costs: observed totals span51.86g–98g, within100g. Commodity ladders retain original price levels and quantities.

*The first v3 run was a functional completion run. Its worker affinity was moved from CPU0,1 to3,4 during execution after an agent coordination mismatch (`v3-affinity-correction.json`). Do not use this wall time as a clean serial/parallel performance headline. The subsequent full API job uses fixed affinity.

## Native capacity experiment

On a separate worker advertising exactly two permits, the same nine real shoulder/enchant requests took31.037s serially and16.187s in batches of two:1.917× speedup. All DPS means/errors/iterations/engine values matched between modes and the original native trace. `native-capacity/` contains the health capacity, complete requests, complete responses and report. This is an experiment on the native computation portion, not a claim that the whole product gets the same speedup.

## Discovered socket correctness issue and correction

The original native export calls its field `socket_colors`, but pinned SimC copies **ItemSparse SocketType indices** into it. The Go API treated those indices as GemType bit masks. In particular a real prismatic socket exported7, which was rejected, and an index14 could have been mislabelled as prismatic.

The real unmodified C++ report is `socket-diagnostic-raw.json`: item240948, socket index7, zero unknown bonuses, verified content tuning and redirected stats. The regression fixture `backend/internal/rotationlab/testdata/socket-metadata-v2-live.json` is extracted from this report.

The normalization is sourced to TrinityCore commit[c4192c00729bfb1edf9d68dcb88e0a33b4c53e33](https://github.com/TrinityCore/TrinityCore/blob/c4192c00729bfb1edf9d68dcb88e0a33b4c53e33/src/server/game/Entities/Item/ItemTemplate.cpp), `SocketColorToGemTypeMask`, and the adjacent header's numeric mask constants. Raw7 maps to14; raw14 maps to FIRE0x1000. Unknown indices and malformed shapes still fail closed. Raw C++ report v2 now becomes **API metadataVersion3**; the C++ simulator and combat mechanics are unchanged. Old API v2 metadata is accepted only for proven all-zero sockets; nonzero v2 becomes unknown. Checkpoint migration and Stage guards are coordinated with the parent/sibling agents.

Before this fix, public previews showed24 socketed NECK item IDs and34 socketed FINGER IDs within10,000g; all58 were rejected. Thus the earlier absence of admissible sockets was a contract failure, **not evidence that the market had no sockets**. See `jewelry-public-socket-audit.json` and the two `*10000-native-metadata.json` captures.

Real auction bonus1808 and13695 witnesses also use the same index encoding. `socket-bonus-probes-v2.json` and `socket-bonus-probes-v3.json` record12 physical auctions across11 IDs. Normalization corrects their sockets while preserving unrelated base-reference failures; those failures are not bypassed.

A separate unmodified native check uses the real public item268265 with two prismatic sockets. Empty / first-only / second-only / both gem configurations preserve positions and produce additive stat changes: gem240869 adds11 mastery/4 versatility, gem240867 adds11 mastery/4 haste, together22 mastery/4 versatility/4 haste. See `native-gem-position-proof*.json`, `.simc`, and `native-gem-expected-effects.json` for the pinned gem effect chain. These real cases have socketBonusId0. The planner's supported purchasable gem domain remains prismatic; this audit does not certify colored or unknown socket families.

## Coverage and scale limits

The enhancement catalog is explicitly a supported subset, and unsupported enchant applicability/reference mismatches remain reported. `complete=true` means the supported exact search finished, not that every item/bonus/enhancement in the game has verified data.

At500g,6,658 non-pet buyout lots exist. The raw16-slot Cartesian size including keep is6.29e35 from known inventory classes, or5.52e37 if each of25 unclassified lots is conservatively possible in every slot. These are **upper bounds**, before class/spec/level/native verification, total-budget pruning, uniqueness and physical-lot sharing. They are not counts of confirmed legal equipment sets. See `all-slots-raw500-upper-bound.json` and its generator.

## Running a captured traversal

From the repository's `apps/web` directory, with an isolated compatible worker running:

```sh
BENCH_WORKER=http://127.0.0.1:58993 BENCH_LABEL=neck100 BENCH_PREPARED=prepared-neck100-v3-lvl90.json BENCH_SOURCE=v3-serial node --no-warnings --experimental-strip-types --import ./tests/auction/resolve.mjs --import ~/Documents/Codex/2026-11-16/new-chat/outputs/auction-live-enhanced-performance/replay-loader.mjs ~/Documents/Codex/2026-11-16/new-chat/outputs/auction-live-enhanced-performance/bench.mjs
```

`prepare.mjs` uses actual saved catalog/entity/reference responses and native metadata. `capture-catalog.py`, `capture-details.py`, and `count-raw-domain.py` document the public capture/count process. `native-capacity.mjs` reproduces the nine-request concurrency experiment against58992. Output paths are local benchmark artifacts, not production state.
