# Ordered prefix and equipment-state controls

Use the [capture protocol](../../../docs/reports/auction-combat/2026-12-20-prune-controls.md).
Run grid.py with the two folders of rotation grid captures. All 36 short/long
comparisons per engine agreed including action timestamps and RNG streams.
Then run equivalence.py on the three r-* files. It compares all request
fields except precision and the entire shorter trace, including warm-up.
SimC discards the first fight and divides by the population size twice
before taking the square root of the squared-deviation sum. All 223 scores
and standard errors matched exactly.

| Serial Retail ledger | Calls and fights | Retrospective minimum |
|---|---|---|
| Vacant shoulder | 12 / 5100 | 6 / 4500 |
| Full neck | 106 / 45050 | 53 / 39750 |
| Quick neck | 105 / 6964 | 53 / 5300 |

This needs knowledge of future calls. In quick mode a single rejected
candidate would waste 68 extra fights if all 100 were scheduled up front.
A speculative implementation would need more than 68% survival to save
fights. In full mode the serial benchmark starts short calls even for singles
unlike the precise-card UI path. Requesting the final first delays early
results. A new process at the next seed is not a valid continuation on all
classes. Keep this instrument offline.

For Forever, run equivalence.py once to export .items. Overlay equipment.go.txt
and equipment_test.go.txt in cmd/gildra-probe, stripping .txt. Run TestState
on the pinned with_db build with STATE_INPUT set to the absolute .items path.
Rerun equivalence.py with the original f-* file. This deliberately broad
diagnostic checks every projected match against the original answers. It is
unsafe as a generic production rule. It keeps non-equipment inputs, slot
positions, non-passive gear and exact accumulated equipment stats.
The only hits in these three controls changed slot 1, the necklace.

| Forever | Physical requests and fights | After projection |
|---|---|---|
| 17 slots | 431 / 47206 | 418 / 44174 |
| Enhanced quick | 206 / 15550 | 197 / 13300 |
| Enhanced full | 406 / 176800 | 321 / 113050 |

Full control finished all 224 receipts in 378.870 s (714.736 scorer CPU s).
The two winners cost 33957 and 11200 copper. pair.py isolates the previously
audited 12034/12025 suffix 12725 pair across all stages, including calibration.
Use f-cold or f-prepare followed by 0 or 1 and the original control arguments.
It is an exploratory scorer wrapper. It does not model odd-batch balancing.

Five alternating replay pairs. Time in milliseconds, median [min, max].
CPU covers the Python decision only. RSS is cumulative process peak in KiB.
Replays fully paid the original combat cost during capture. They count
potential skips, not measured wall-clock savings.

| Input | Base wall | Trial wall | Base CPU | Trial CPU | RSS |
|---|---|---|---|---|---:|
| Shoulder | .015 [.006,.020] | 101 [79,138] | .015 [.006,.019] | 101 [79,137] | 39096 |
| Neck full | .047 [.025,.076] | 1017 [924,1161] | .047 [.025,.077] | 1009 [919,1122] | 281676 |
| Neck quick | .048 [.011,.070] | 1250 [1078,1278] | .048 [.012,.070] | 1236 [1063,1272] | 432140 |
| 17 slots | 421 [390,452] | 478 [388,495] | 420 [390,446] | 474 [377,482] | 102812 |
| Enhanced quick | 232 [226,238] | 239 [224,250] | 228 [225,238] | 232 [224,250] | 54760 |
| Enhanced full | 252 [235,313] | 274 [255,315] | 252 [235,312] | 274 [255,315] | 112768 |
