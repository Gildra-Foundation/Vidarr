# Quick auction selection: browser verification

**152 / 152 distinct checks passed**, including the focused quota rerun against commit `0eceaf06746107b249fc076b36c721e6ecf077ca`. Tested English and Russian at 390px and 1440px. All recorded product hashes match this commit and remained unchanged during all final runs; private servers shut down with their ports verified closed.

| Browser suite | Passed |
| --- | ---: |
| New quick/full workflow (13 cases × 4 projects) | 52 |
| Full assembly, quota, error and recovery regressions (9 × 4) | 36 |
| Existing ownership and cancellation regressions (7 × 4) | 28 |
| Result display and shopping regressions (9 × 4) | 36 |

The default stops after at most three completed discovery turns or the cooperative 45-second budget, then runs at most one assembly turn when eligible options exist. An active server turn can outlast this budget; this is not a guaranteed 45-second total. Clock-controlled tests verified that a stopped quick run does not keep submitting work.

Explicit Full search resumes the same server search with exact variant/lot exclusions and the original budget precision. Tests cover negative individual comparisons, combination-only options, empty results, completed and active recovery, lost POST responses, failed initial recovery, cancellation acknowledgements and quota waits. Quick results retain the “best among checked” qualification and do not claim exhaustive completion. The native precision fields were preserved in synthetic responses; no native engine configuration changed in this work.

These checks mount the actual current React component in a private loopback Next harness using synthetic jobs, prices and DPS. They did not authenticate, create production jobs, measure real search duration, or establish real-character result quality. Fonts are the verified local Inter 400 and Alegreya 500 bundle; other deployed weights are not represented.

The raw quick/full report records the pre-commit HEAD because the already-final files were committed while the run was active. Every recorded product hash was independently matched to `0eceaf06746107b249fc076b36c721e6ecf077ca` afterward.

The first 116-case run passed 113 checks and hit three instances of the same test-only strict locator error: both progress and stale-price status nodes were present. The queue assertions now select the queue text explicitly. All eight affected quota checks then passed across both locales and widths. The original failed report is retained rather than overwritten.

Evidence: [quick/full and ownership JSON](quick-full-final.json), [quota rerun JSON](quick-full-quota-final.json), [result and shopping JSON](quick-result-shopping-final.json), [compact summary](summary.json).

Screenshots: [quick EN mobile](quick-en-390.png), [quick EN desktop](quick-en-1440.png), [quick RU mobile](quick-ru-390.png), [quick RU desktop](quick-ru-1440.png), [full EN mobile](full-en-390.png), [full EN desktop](full-en-1440.png), [full RU mobile](full-ru-390.png), [full RU desktop](full-ru-1440.png).
