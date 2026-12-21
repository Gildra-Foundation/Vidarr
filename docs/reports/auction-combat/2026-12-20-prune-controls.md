# Auction fight-count controls

Base e8c7523d34, December 20. Same [frozen inputs and limits](2026-12-20-rotation-controls.md).
Xeon D-1520. Two CPU quota per simulator. Two scorer lanes on Forever.
Release binary SHA-256 prefixes bc8850701519de6f (Forever), 4c6a8158718d5714
(Retail). DEV web, simulation and Forever image prefixes ae33ad347b58,
2532c63c2f63 and 6141f96ebea8. The service builds stayed unchanged for capture.
The controls overlapped on a shared host. Single-run times describe that load.

| DEV SimC HTTP control | calls | iterations incl. probes | seconds |
|---|---:|---:|---:|
| 83 offers, neck, quick | 105 | 6964 | 39.213 |
| same, full | 106 | 45050 | 175.112 |
| vacant shoulder, full | 12 | 5100 | 19.757 |
| same, cold weights | 12 | 6700 | 23.139 |
| same, prepared | 12 | 1700 before + 5000 after | 5.204 before + 16.794 after |

The serial benchmark matched the prior sequences and result hashes. It
does not exercise the web mixed-slot batcher or preciseSingleCards. The
latter can omit short single measurements already. Do not extrapolate its
fight counts to an authenticated UI run.

Forever EU111, Fury 17 slots, vacant neck, 10000 gold, cold quick
47206 fights in 80.471 s, 154.667 scorer CPU seconds. Preparation 8160
in 14.704 s, click 39046 in 75.538 s. Both returned result digest
3e6f3c21c40d16e7… with identical ordered samples after accounting for
preparation. On the enhanced 224-configuration 4-gold neck control, quick
needed 15550 fights in 32.181 s. This bounded full-search control tests
both objectives. It is not the Cartesian product of the 17-slot auction.

## Reproduction

Use a private empty directory P with umask 077. Keep all intermediate files
outside Git. The scripts live in scripts/auction-combat/prune.

* Run capture.py in place of forever_control.py with identical arguments.
  Save stdout as f-cold, f-prepare, f-quick and f-full. The first line holds
  the control, the second is a private request ledger.
* Generate a private replay module with observer.py. Replay saved Retail
  controls for one repetition with the normal loader, WASM and vacancy
  settings. Set OUTPUT to r-quick, r-full or r-paid. Each request digest,
  order and result must match before use.
* Mount profile_test.go.txt as a temporary go test overlay in
  backend/internal/rotationlab and run TestPrivateCapture with P and D
  exported. D contains the pinned capture-enabled baseline-trace SimC.
  This exercises the worker's profile and argument generation and checks
  the reported means against the live scores. Use an empty trace directory
  to avoid appending to previous captures.
