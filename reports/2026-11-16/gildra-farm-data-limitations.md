# Difficulty and key selection: evidence and remaining data

Implemented locally on 2026-11-16. No production changes.

## Delivered scope

Requests accept separate dungeon difficulty (`normal`, `heroic`, `mythic`, `mythic-plus`), raid difficulty (`raid-finder`, `normal`, `heroic`, `mythic`), and a Mythic+ key when that mode is selected. Missing settings retain Normal dungeons, Raid Finder and the existing world activity. Keys must be numeric safe integers 2–99; this is an input bound, not a claim of supported rewards. Keys attached to another mode, unknown values and string coercion are rejected.

The requested scope reaches the runner and result identity. Raid selection never inherits the LFR queue item-level gate. Mythic+ uses the eight dungeons confirmed in [Blizzard's Season 2 announcement](https://news.blizzard.com/en-us/article/24294369/midnight-season-2-is-now-live), rechecked 2026-11-16, rather than the previous season's Normal dungeon list.

The runner returns explicit unsupported reasons and counts only queried instances as checked. Accessible unsupported sources force incomplete coverage, even with zero candidate items. Missing catalog acquisition pairs also make coverage incomplete. Compatible source items may be listed for inspection; no unverified item receives a claimed obtainable item level, bonus list, stats or DPS improvement.

## Recovered client evidence

A retained local audit at `~/gildra-farm-endgame-checks-20261024` contains a larger projection and an unmerged implementation patch. `reproduced.json` has SHA256 `f7ec0c96424ace3279380e96a81de7a7e84f80560da9850d4687fbfe6e23f8d0`. Its JSON matches the projection in the retained patch. The checked-in original projection's source identity, every original table row and every game-table row are unchanged in the extended projection.

The recovered projection adds five journals and same-build Difficulty / MapChallengeMode evidence. The original Difficulty DB2 SHA256 is `9a298045685d56984b2281f53f96d978994b30b7fffbc48d5b59a80a7b58693c`; MapChallengeMode DB2 SHA256 is `f6addcfadcc8f2159a2431aafd29966121ec107316c8b6e5f4858bd03b7ab32a`. Both were recalculated from the retained DB2 bytes and matched the projection's provenance; projected rows match the retained decoded files. The original full source-table artifacts are no longer all present: many retained symlinks target removed checkouts. This work does not claim a fresh extraction of every table.

Verified mappings in client build 12.1.5.70391 / static build 12.1.5.70077:

| Source | Difficulty ID | Item context |
| --- | --- | --- |
| Normal dungeon below level 90 | 1 | 17 via verified picker |
| Normal dungeon at level 90 | 1 | 1 via verified picker |
| Raid Finder | 17 | 4 |
| Normal raid | 14 | 3 |
| Heroic raid | 15 | 5 |
| Mythic raid | 16 | 6 |
| Mythic+ dungeon | 8 | 16 |

Exact reward resolution remains limited to the existing supported Normal leveling chain. Its fresh Blizzard build/phase control, exact source-generated bonuses, independent curve/stat checks and native simulation guards are preserved.

## Exact blocker and next evidence needed

The projection identifies reachable endgame bonus groups and their `ItemBonusListGroupEntry.SequenceValue` ranks. It does **not** provide the source rule mapping a boss/key to one exact rank. `ItemBonusTreeNode.IblGroupPointsModSetID` values such as 4366, 4426 and 4427 refer to that opaque rule. The older retained implementation hardcoded rank arrays using third-party guide tables. That portion was not reused: reaching a bonus group and resolving its item level does not prove that the requested boss/key awards that rank.

Raid and Mythic+ therefore return `reward_sequence_unverified`; level-90 Normal has the same existing sequence limitation. Heroic/Mythic-zero dungeons return `difficulty_unverified`, because this bounded projection does not contain their complete map/reward rows. World rewards retain `world_rewards_unverified`. This is partial source/context support, not completed endgame upgrade recommendations.

To enable exact endgame rewards, obtain same-build source evidence for the point/rank transform or observed unupgraded rewards with authoritative source difficulty, boss/key and exact context/bonus/modifier identity. Preserve source provenance and test at least the +2/+3, +4, +5/+6, +7/+8, +9/+10 boundaries and ordinary versus rare/final-boss raid drops. A native worker accepting a handcrafted bonus list proves how that list simulates; it does not prove the drop is obtainable.

For Heroic/Mythic-zero, reacquire the matching build's MapDifficulty and related context/tuning/tree closure as well. Re-run `node scripts/build-gear-farm-rewards.mjs --source-dir <verified-source-directory>` after restoring complete verified source inputs. Preserve failure on absent player-condition proofs or inconsistent build hashes. A future build must pass the fresh Blizzard control before any recommendations.

## Verification

`scripts/test-gear-farm-settings.mjs` covers defaults, invalid keys, selected scopes, real raid/context mappings, exact Mythic+ roster, unsupported contexts/ranks, no remote resolution of unsupported variants, and missing catalog records. Existing reward-generation tests continue to verify exact bonuses, conditions, seasons and item levels. Existing farm/upgrade tests preserve compatibility and significant-only DPS recommendations.
