# Forever auction selection

The scorer ranks affordable purchases by maximum DPS and positive DPS gain per gold relative to the player's equipped gear. The initial inventory in coverage.json records the two upstream revisions, game stat indices, derived stat indices, engine input keys and available profiles. An entry records a calibration obligation. Measured weights belong to a profile, encounter and engine revision.

Regenerate the inventory from the two Git checkouts and run the regression suite.

```sh
python3 scripts/forever-auction/inventory.py "$FOREVERSIMS_CHECKOUT" "$WOWSIMS_CHECKOUT" --check
python3 -m unittest discover -s scripts/forever-auction -v
```

## Acceptance criteria

1. Cover all nine playable classes, their damage profiles, every market stat and the eligible equipment slots. Record the applicability of each stat, including derived/display-only values, and resolve unsupported combat mechanics explicitly.
2. Measure marginal DPS using paired fights on independent gear profiles and multiple step sizes. Keep units, sampled deltas, seeds, confidence intervals, enchant/set effects and engine versions. Verify hand, weapon-type and slot interactions by moving the same stat with the rest of the combat configuration fixed. Exercise hit caps and stat trades.
3. For each class, compare both recommendations against direct simulation of every affordable basket on bounded market sets and held-out seeds. Check receipts, inventory, unique items, two-handed weapons, prices, cost and gains. Reuse an exact result only with a combat equivalence proof. Estimated weights determine when candidates run. Record fights, wall time and time to the first recommendations.
4. After the cross-class formula is verified, connect real auctions, player profiles, shared budget and both recommendations to the dev website. Verify the complete browser flow, progress, unsupported or expired input, restarts and the final receipts.
5. Publish each tested increment under the owner's GitHub attribution and deploy its commit to the dev environment. Verify the deployed revision and the applicable behavior. The final gate requires dev browser results for every class and a reproducible accuracy and performance report.

## Paired calibration

Build the native scorer using Cargo and the upstream ForeverSims Git checkout. The build reads the pinned Git object and includes the matching catalog, license and revision.

```sh
scripts/forever-auction/build-engine.sh "$FOREVERSIMS_CHECKOUT" "$ENGINE_BUNDLE"
python3 scripts/forever-auction/verify_native.py "$ENGINE_BUNDLE"
python3 scripts/forever-auction/calibrate.py --bundle "$ENGINE_BUNDLE" \
  --spec warrior-fury --slots wrist finger1 main_hand --stats agility spellPower \
  --steps 8 16 --seeds 41103 91103 --iterations 64 --output warrior-fury.json
```

For a named stat, slot and step, the weight is the mean of the per-fight differences in DPS divided by the step. The reported standard error uses those same paired differences. Each second seed starts a disjoint series. The native bridge adds the permanent bonus to one occurrence of the equipped item before class conversions, buffs and set processing. This preserves item identities, including duplicate rings. The independent ring test replaces an item with a stronger version through the ordinary gear path and compares every fight.

The class-slot pilot in benchmarks/class-slot-pilot.json.gz contains the full measurement records for the two stats, three slots, two step sizes and two seeds above for all 20 base DPS profiles. Per-profile inputs, binary and catalog hashes accompany the measurements. Eleven profiles have unresolved equipped effects. A flat response records the observed profile and step. Rating conversions, weapon properties, other gear profiles and market recommendation accuracy require separate checks.

The baseline dev run in benchmarks/native-wrist-matrix.json.gz covers every base profile in the inventory, including healer and tank profiles measured for DPS. It contains 4,104 native-unit slope measurements from 532,224 fights. Each of the 38 named stats was perturbed on the wrist by 1 and 4 units on disjoint 128-fight seed ranges starting at 230101 and 287601. The archive identifies the exact pre-reconciliation engine and catalog hashes used. Seventeen profiles reported unresolved equipped effects.

## Auction rating units

The calibration CLI accepts native stat keys and verified market stat names. For example, `--stats StatHitRating StatCritRating --steps 1 4` measures DPS per point of rating. The scorer changes every affected channel on the same item in the same fight. At level 60, ten hit rating or fourteen crit rating grants one percentage point in melee, ranged and spell attacks. The shared engine inherits melee hit in its ranged hit calculation. It needs a separate ranged crit input. The Paladin engine uses fractional probabilities after its own conversion.

catalog_ratings.py reads pinned ForeverSims and WoWSims sources. The build applies its base-item rating records to both native paths. The current inventory reconciles 299 unconditional base items. Compared with the original shared catalog, 224 have a different numeric stat. The Nov 28 EU Alliance snapshot includes 137 buyout listings across 18 such item IDs whose item payload contains only the base ID. Suffixes, conditional items and items with other unresolved rating sources require separate handling.

Regenerate the inventory with `python3 scripts/forever-auction/catalog_ratings.py generate "$FOREVERSIMS_CHECKOUT" "$WOWSIMS_CHECKOUT" --check`. The real-lot check uses `python3 scripts/forever-auction/verify_ratings.py "$ENGINE_BUNDLE" "$WOWSIMS_CHECKOUT" "$SNAPSHOT_GZ"`. It compares the ordinary equipped, corrected weapons against an independently perturbed version of each item on two combat profiles. The receipts and expected sheet deltas are in benchmarks/market-rating-weapons.json.

## Rating placement across occupied slots

Run `python3 scripts/forever-auction/slot_ratings.py "$ENGINE_BUNDLE" rating-slot-matrix.json.gz` to repeat the placement experiment. The checked archive in benchmarks contains 54 preset entries from nine classes and 27 specializations. Four pairs use identical input profiles, leaving 50 distinct inputs. Across 225,664 fights, all 6,944 measured hit- and crit-rating placements exactly reproduced the per-fight DPS of the reference slot for the same profile, seed and increment. This measures a permanent bonus placed on an otherwise unchanged item. Its scope excludes exchanging weapons, set bonuses, procs or the item itself. The archive retains unresolved engine mechanics for each baseline.

## Bounded auction controls

The auction search in auctions.py accepts a class-eligible domain of base item IDs per slot, the original gear, and one shared copper budget. It debits whole buyout listings once, credits owned copies, and checks unique items, equip-limit categories and two-handed weapons across the whole set. Supply both hand domains to search complete weapon pairs. Annotated auction variants are counted separately. Marginal weights order the trials. The winning DPS and positive gain per gold come from fights on every affordable assignment in the supplied domain, including the original gear.

Run `python3 scripts/forever-auction/verify_auctions.py "$ENGINE_BUNDLE" "$WOWSIMS_CHECKOUT/assets/database/db.json" scripts/forever-auction/benchmarks/market-slices.json.gz scripts/forever-auction/benchmarks/market-controls.json.gz --check` to replay the controls. Add `--snapshots "$EU110_GZ" "$EU111_GZ"` to verify extraction against both original market responses. The stored slices contain all listings for the selected item IDs and the SHA-256 hashes of the complete uncompressed source documents.

The Nov 28 and Dec 2 EU snapshots contain 140,447 and 168,475 auctions respectively. These controls use three initially empty slots on one test character per class, with 10,000 gold shared between them. The slice includes all ordinary neck, back and wrist base items whose supported permanent stats match both catalogs exactly and have no unresolved item-specific conditions. Class, level and armor restrictions further narrow each character's choices. The rest of the gear comes from the specialization preset and retains its engine diagnostics. The independent enumeration repeats the fights using the same 64 seeds as the picker for each basket. Across the two markets, all 612 baskets reproduced their DPS, receipt and gold efficiency exactly, including both winners on all 18 cases. The picker ran 39,168 fights plus 4,416 weight probes, and the reference ran another 39,168. This control establishes agreement within the tested engine, market slice and seeds. It does not measure complete-market latency or cover suffixed items and unmodeled combat effects.

## Independent raw power channels

The converter accepts 31 of the 39 raw WoWSims stat types. Melee AP and ranged AP, and spell damage and healing, are independent in the market data. The shared native engine automatically adds equipment melee AP to ranged AP and uses generic spell power for healing. The conversion compensates for those inherited contributions. An item with 16 melee AP and 16 ranged AP therefore gives exactly 16 in each channel. A point of damage-only spell power leaves the healing contribution unchanged. School damage and magic resistances use their specific native fields. Dedicated Paladin uses its own stat sheet; unmodeled terms remain visible in calibration output. A recognized input unit records its translation. Damage response still depends on the profile and modeled mechanics.

Run `python3 scripts/forever-auction/verify_market_power.py "$ENGINE_BUNDLE" "$WOWSIMS_CHECKOUT/assets/database/db.json" "$EU111_GZ"`. The six controls use five real base listings. Each restores independent source stats to the same equipped item, preserving weapon properties and other gear. The test compares the resulting sheet and every fight against normal equipment. It also checks isolated melee/ranged and spell/healing deltas. The original three-slot auction controls freeze their stat eligibility to primary stats, armor and dodge rating for replay.

## Can weights alone select the winners?

The additive estimate multiplies each stat on a candidate by its measured marginal DPS on the starting character and sums the terms. The control in verify_weight_ranking.py applies that estimate to all 612 affordable baskets from the two market slices. It ranks the estimated gains by DPS and by gain per gold using the actual receipts. A second exhaustive search reruns all baskets for 750 fights each, split across two independent ranges of 375 seeds, separate from both calibration and the original 64-fight search.

Across the 18 class/market cases, the estimate alone selected 6 of 18 maximum-DPS baskets and 16 of 18 best-value baskets in the 750-fight run. The largest loss was on the marksman hunter on EU 110. Its predicted DPS winner scored 6.12 DPS below the measured winner, with gaps of 6.43 and 5.82 DPS in the two seed ranges. Its value winner lost 1.14 DPS per gold. The original exhaustive 64-fight search retained 14 of the 18 DPS winners and all 18 value winners on the longer run. The winner of a finite simulation is an estimate of expected DPS. The report retains individual basket averages, matched-seed differences and paired standard errors. The search uses the weights for ordering and simulates every eligible affordable basket in the tested domain.

Reproduce with `python3 scripts/forever-auction/verify_weight_ranking.py "$ENGINE_BUNDLE" "$WOWSIMS_CHECKOUT/assets/database/db.json" scripts/forever-auction/benchmarks/market-slices.json.gz scripts/forever-auction/benchmarks/market-controls.json.gz scripts/forever-auction/benchmarks/market-heldout-rank.json.gz --check`.

The 31 supported market units have 6,696 paired slope estimates on 54 preset entries (50 distinct inputs, all 27 profiles and all nine classes). The 435,456-fight wrist calibration uses steps of 4 and 14 units and independent 64-fight ranges starting at 1704101 and 1814101. Regenerate with `python3 scripts/forever-auction/market_weights.py "$ENGINE_BUNDLE" market-stat-matrix.json.gz`. The archive records the remaining eight raw fields and the dedicated Paladin engine's unmodeled terms for each applicable measurement. A flat slope on a preset is specific to its encounter, gear and sampled fights.

## Independent game-stat coverage

The reference folder contains a separate WoWSims Forever combat scorer and nine complete control requests, one per class. It operates directly on the game's 39 raw stat indices. For these characters the archive in benchmarks/reference-market-stats.json.gz has 1,404 character-level marginal weights. A separate sweep moved the same raw bonus through every occupied slot and compared each resulting fight against adding that stat to the character. It exercised 146 occupied slots, 11,388 slot probes and 273,312 paired trial fights. This includes both hands on the dual-wielding warrior and rogue. These probes change a raw item stat while retaining the item's identity and its weapon properties. Weapon replacement, conditional effects, gear interactions and the market budget require separate tests.

The reference exposed effects missing from the native market translation. Haste affected all nine control characters, and expertise affected the paladin, warrior and rogue on these inputs. The archived reports preserve the measured values, per-seed uncertainty and zero responses. The independent solver records DPS for its own character and encounter. Mixing absolute DPS from different combat engines in a single ranking would invalidate the comparison.

## Pricing auction suffixes

The market catalog resolves the base ID and random suffix together. An unannotated base item and each verified suffix have separate buyout quotes and separate inventory counts. Unrecognized or missing suffixes, other modifiers, and ambiguous scaling have distinct coverage counters. The combat request equips the original item and suffix IDs; the linear estimate reads the rounded stat allocation from the same suffix.

The two frozen EU Alliance houses contain 9,951 and 15,461 buyout listings with a single verified suffix and no additional modifiers. The two-ring experiment uses all 16 suffixes of Iridium Circle present in both snapshots. The selected character profiles start with two empty ring slots. Across nine classes and the two markets, 5,040 purchasable ordered pairs produced the same individual fight results when the ordinary suffix was equipped and when its rounded stats and pseudo-stats were independently restored to the base ring. The houses are shared test inputs for this combat-and-pricing comparison. A playable shopping recommendation also needs a market the character's faction can access.

Run `python3 scripts/forever-auction/verify_variants.py "$REFERENCE_BUNDLE" "$WOWSIMS_CHECKOUT/assets/database/db.json" "$EU110_GZ" "$EU111_GZ" --full` to replay the experiment. The default verifies all physical receipts and replays the baseline and both winners for each class and market.

## Shopping on an imported player

`market_search.py BUNDLE DATABASE SNAPSHOT PROFILE --budget-gold 10000 --house-faction 1` uses the independent WoWSims Forever combat worker throughout one search. The CLI expects an actual WoWSims player with equipment, an explicit APL and an encounter, and a snapshot carrying its publication time. Faction 1 is Alliance, 2 Horde and 3 neutral. The caller must take the faction from the official house directory. The supported equipment types and race restrictions are generated with `build_equipment_rules.py CHECKOUT --check`.

Quick mode measures market-stat slopes on this player, then screens up to 72 affordable baskets at 32 and 100 iterations. A candidate survives if its upper estimate can still compete with a lower estimate on either objective. The margin is three paired standard errors with a floor based on 10% DPS dispersion. This is a heuristic and may miss the best basket. Only 750-fight scores can become recommendations. Full mode verifies the preview at 750 iterations and walks the remaining domain without statistical screening. It skips invalid and unaffordable prefixes, crediting all owned copies when computing a lower bound on cost. Both modes price specific buyouts under one budget, account for existing enchanted equipment, and report a positive DPS-per-gold winner only when a paid upgrade was found. Other auction contexts, scaling variants and unrecognized suffixes are counted separately. The publication timestamp identifies the prices used by a search.

The site calculates all 39 raw-stat weights for the imported player even if a particular market lacks that stat. It uses two independent 48-fight ranges, each at +4 and +14 units. Each marginal estimate is the mean of the per-fight DPS differences divided by the perturbation. The result retains both seed ranges and their paired standard errors. Ranking averages the two step estimates. A repeat search can reuse this calibration only for the same private browser owner, complete combat profile, measurement settings and deployed worker release. Changing auction or budget can reuse it. Recommendations always use the requested equipment in the combat engine.

### Stat caps and changing marginal returns

The search measures up to three interacting stats at the corners of the range of ordinary equipment changes. It also measures individual responses for up to six changing stats. Ratings for hit, expertise, crit, haste and armor penetration take priority even when their initial weight is zero. Bounds include losing stats from an equipped item. Independent slot extremes give an outer range. A particular extreme may require more gold than the selected budget.

Each curve starts at the original character, with half and full changes in either available direction. Two matched 32-fight streams measure the differences at each point. A flat interval requires identical results in every paired fight. A zero mean with nonzero dispersion is recorded as noise. The worker refines possible breakpoints and can confirm one noisy rating plateau with longer 160-fight streams. Those replace the pilot values for that axis. The cap on this additional calibration is 4,608 fights. Private reuse requires identical profile, release, axes, ranges and sampling contract.

For each applied curve, subtract the one-axis contribution of the corner surface at the unchanged character and add the piecewise gain at the **total** stat change. This retains interactions between axes. Ordinary stats keep the previous estimate if measurements do not distinguish curvature from noise. The result includes the observed offsets, DPS gains, paired errors, segment classifications and sampled breakpoints. WoWSims supplies fight samples only. These observations cannot establish a universal hard cap.

The quick preview retains uncertain threshold crossings for simulation, widens estimates for paired error, and reserves some of its 72 places for affordable replacements near observed breakpoints before slot ranking. The preview has finite capacity. It cannot guarantee that every crossing will be tested. Full mode uses this ordering and still visits the remaining domain. Special effects, enchantments and hand changes cannot be eliminated by the plain-stat screen.

Run the following from `scripts/forever-auction` with the pinned engine and database. The mutation runner works on temporary copies and checks a targeted set of faults. The market fixture holds four previously unused buyouts per profile on each of two auction dates, 2 and 3 December 2026. The nine combinations per profile include keeping either or both slots empty. The independent oracle equips all nine and reconstructs the receipts. Repricing the same equipment on another date reuses the same combat draws.

```sh
python3 -m unittest discover -q
python3 mutate_stat_curves.py
python3 verify_stat_curves.py "$REFERENCE_BUNDLE/score"
python3 verify_curve_markets.py "$WOWSIMS_CHECKOUT/assets/database/db.json" "$REFERENCE_BUNDLE/score"
```

### Equipped stats and repeated swaps

Both ranking passes include the permanent stats of each equipped enchant, even without an upgrade market. Replacing an enchanted piece loses those stats. The joint estimate applies the total change across slots, including permanent stats on weapons. The separate hand DPS coefficient is applied once. The preview widens each gain interval by three times the sum of absolute stat changes multiplied by the corresponding slope standard errors, averaged across steps. The same seeds contribute to multiple slopes.

When the merged quick list exceeds its limit, the worker can sample up to 24 recurring changes at 32 paired fights each. It keeps paired slots together and groups changes affecting set bonuses. Only independently legal and affordable changes qualify. If the observed gain differs from the forecast by more than two paired standard errors, the ranking adds the difference once per matching group. This preserves the modeled cross-stat interaction. Those samples count toward simulationFights and can be reused in round one. Corrections only affect the order of the quick list. The full search never runs these probes.

Run `python3 verify_equipped_weights.py "$WOWSIMS_CHECKOUT/assets/database/db.json" "$REFERENCE_BUNDLE/score"` to compare the first 32 fights with the corresponding prefix of 750 for all nine profiles. For every ordinary stat enchant in the profiles it also verifies fight-by-fight equality when its measured stats are moved into player bonuses.

On EU 111 at 14:18:51 UTC on 6 December 2026, the 17-slot Fury example with 10,000 gold was scored against the 122 distinct alternative baskets from b44a0081a before its final screen. The mean absolute error of the joint DPS gain estimate fell from 35.69 to 12.63 DPS against 750 fights per basket (seed 3241701). An independent seed (6314807) on every third basket gave 34.71 and 12.73 DPS respectively. These estimates are specific to that cohort. The early rounds share the main seed with the final simulation. Neither the calibration nor the sample of 122 establishes optimality across the entire auction.

### Combat, prices and recovery

Two persistent WoWSims processes receive alternating entries of each batch. The private sample cache holds at most 8,192 entries for up to a day. It keys results by release, browser owner, profile, equipment, encounter, iterations and seed. Only ordinary passive ring permutations share a combat key. Both assignments keep their own receipts. Repricing always uses the selected auction snapshot.

Set `enhanced: true` with `mode: "full"` to include permanent upgrades. Equipment costs the entire buyout while the house’s commodity feed charges per unit. The two timestamps expire independently after six hours. The first expiry stops the search. A matching owned enchant stays free. Overwriting it consumes a product. The item and its enchant cannot move independently. The pinned WoWSims ItemSpec reserves the gems field and the picker has no socket operation.

`permanent-items.json` maps tradeable product IDs to the simulator effect, equipment type and display name. The source is the Blizzard EU Forever static item search for consumables in the Permanent subclass (0/6), plus scopes in 0/14. Match the name or direct kit ID against the pinned WoWSims catalog. Bracer agility scrolls 273597 and 273614 give 9 and 5 respectively according to the item use spells. Exclude recipes, the placeholder vellum and fishing line. Only priced products compatible with the equipped piece are offered.

The optional main `encounter` and up to three `compareScenarios` entries use `scenario`, `targets` and `fightLengthSeconds`. The default keeps the imported encounter. Presets clone the first target for 30–300 seconds and up to eight enemies. Execute spends the entire fight in the final phase. Comparisons rescore original gear and the two main winners.

POST `{"resume":"<job id>"}` from the same browser to continue a stopped search. This creates a new job ID bound to the original inputs, release, price snapshots, verified leaders and last completed batch. Incomplete batches can reuse finished combat samples. Expired snapshots or changed releases require a new search. The site never returns the uploaded profile in job status.

## Caps and weapon context

Nine real-market weapon replacements switch weapon type on nine different control characters. Across their equipped and replacement weapons, two seed ranges compare +10 agility, strength, intellect, hit rating and expertise rating on the player versus each occupied hand. All 14,784 paired hand placements match the player increment fight for fight. Replacing the whole weapon changes measured slopes, by up to 1.05 DPS per stat point on these samples. After adding 600 hit or expertise rating, another 10 rating changed none of 3,456 matched fights. This is a saturated control for these encounters, not a universal cutoff. Reproduce the archived calculations with `verify_weight_context.py SCORE DATABASE benchmarks/weapon-weight-context.json.gz`.

## Dev browser acceptance

The RU and EN forms are at `/ru/wow/forever/auction` and `/wow/forever/auction`. They accept an imported player or a labeled example. Browser jobs are private to the initiating browser, survive a reload, publish current leaders, and price the entire basket against a fixed EU Normal snapshot. Stopping a search or reaching the lifetime of those prices preserves verified recommendations.

Export the nine control imports with `python3 scripts/forever-auction/verify_site_search.py profiles "$CHECK/profiles"`. Run `node apps/web/scripts/verify-forever-auction-dev.mjs "$CHECK"` against dev. It alternates mobile RU and desktop EN, submits actual exports, checks restoration after refresh and owner isolation, and writes the results and timings. Each character has two empty trinket slots. The test selects the first trinket slot, a 10,000 gold budget and full search. The other slots, class talents, buffs, weapons, APL and encounter remain those of the selected profile.

The separate `verify_site_search.py verify DATABASE SCORE PROFILE RESULT SNAPSHOT` command enumerates the real single-slot buyouts independently from the optimizer, fights every affordable legal choice, and verifies both orderings, item identities, payments, receipts and DPS. It requires the exact snapshot named by the result. `node apps/web/scripts/verify-forever-auction-recovery.mjs "$CHECK"` additionally checks cancellation with a retained leader, cross-faction rejection, same-owner weight reuse and quick shopping across all 17 slots. Its `recovery.json` can be passed to `verify_site_search.py quick DATABASE SCORE RESULT SNAPSHOT` to independently replay the reported gear and check the cheapest whole-lot receipts.

The [dev acceptance report](benchmarks/dev-site.md) records the nine site runs, a real budget where the two objectives select different purchases, a full-to-quick restart and the commands to replay the frozen receipts and combat samples.

When the player selects weapon slots, the picker also measures DPS gained per unit of main-hand, off-hand and ranged weapon DPS. Those three coefficients have their own paired perturbations, uncertainty and private calibration cache. The ordering uses the coefficient of the candidate's actual slot. The combat engine still equips the complete weapon including its speed, damage range, weapon type, skill and effects for every recommendation. The nine-class archive can be replayed with `verify_hand_weights.py SCORE benchmarks/weapon-dps-weights.json.gz --check`.


Run `node apps/web/scripts/verify-forever-auction-enhancements.mjs "$CHECK"` against dev to test a hunter export with its scope removed. The test checks real price receipts, both winners, three comparisons, a repeated search, keyboard controls and mobile/desktop layout. It needs available scopes on EU 113 within one gold.

## Reconciling dungeon encounter labels

The original dungeon tables can group items under an event or another participant. For rows rejected with `bossOrZone`, `dungeon_evidence.py` reads an offline English Forever item page named `<item-id>.html` in the supplied directory. The checked-in `dungeon-evidence.json` lists each card URL and the SHA-256 of the response captured on 2026-12-08. Only JSON payloads are read. No remote JavaScript is run.

Run `python3 dungeon_evidence.py --database /path/to/db.json --pages /path/to/pages` with the original captures to repeat the extraction. A refreshed page may have a different hash, even for an unchanged drop. For an intentional refresh, use `--write`, inspect the difference, then regenerate with `python3 loot_catalog.py --database /path/to/db.json --write` and check `python3 picker_media.py /path/to/db.json`. Both identity checks must agree on item, levels, zone and creature. A friendly creature is excluded at search time for its own faction and for unknown factions. The auction house faction cannot establish the player's faction.

Observation pairs in the evidence file are counts of occurrences and trials per provider. They belong to that NPC and item. Providers can overlap. Do not combine them or use an NPC sample as a player's probability per dungeon clear.
