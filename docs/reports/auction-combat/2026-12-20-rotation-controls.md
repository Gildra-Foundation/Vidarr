# Rotation controls on DEV, 20 December 2026

Pinned at 18:50 UTC before changing either simulator. Revision 3b5d01d4fa,
Xeon D-1520 at 2.2 GHz, eight logical CPUs, unchanged two-CPU quota per
combat service. Forever market code at c7758d4f08667cff5641ea3e5dcc3e9d852e2953 with
the existing DEV scorer and Go PGO. Retail uses 18428cd plus DEV patches.
The current Retail service has BOLT applied. Compare unprofiled prototypes
against their matching unprofiled control before testing a release candidate.

| Private input or executable | SHA-256 prefix |
| --- | --- |
| Forever EU111 | ca217066c76cd48d |
| Forever EU111 with enhancements | f901484d2822be39 |
| Forever scorer | bc8850701519de6f |
| Retail service executable | 4c6a8158718d5714 |
| Retail neck 10,000 gold | 37c62e0eba51800b |
| Retail shoulder 500 gold | 7904688986892f39 |
| Forever public controls | cc71d5337b1f3322 |
| Retail MID2 Fury, Fire, Shadow | e872cca507063e3d, 9b855fc9b9970d08, 26c56790522f03cd |

## Search controls

Single runs under varying shared host load. These establish work and result
identity. Use alternating pairs for speed decisions. All times in seconds.

| Fixture | Preparation | Click | Fights after click |
| --- | ---: | ---: | ---: |
| Forever Fury, 17 slots, vacant neck, 10,000 gold, quick | 0 | 89.224 | 47,206 |
| Same with weights prepared | 30.554 | 99.090 | 39,046 |
| Retail shoulder, vacant, full with weights | 0 | 24.881 | 6,700 |
| Same with weights prepared | 6.198 | 18.927 | 5,000 |
| Retail neck, 83 offers, quick | 0 | 49.950 | 6,964 |
| Retail neck, 83 offers, full | 0 | 257.369 | 45,050 |

Forever used 8,160 fights before the prepared click. Both searches scored 45
builds and returned the same two paid recommendations. The cold run spent
1.778 s on the profile, 23.080 on weights, 0.978 on weapon weights and
62.169 on simulations. The quick search did not exhaust the market.

Retail reused 1,700 fights after preparing the baseline and 1,600 probe fights. Both
shoulder recommendations were confirmed. Neither neck run found a confirmed
paid upgrade. Request order and results matched the corresponding controls.
These Retail fixtures only exercise individual slots. They cannot establish
a time for a 17-slot search. Transport includes time spent in the simulator.

## Trace qualification

Run scripts/auction-combat/rotations/README.md. Both test builds reproduced
six smoke cases twice, then each produced 54 reference cases. All 15,876
ordered samples per engine matched the scorer or capture-only binary. The
trace reader rejected swapped records, incomplete rows, zero activity and
individual changes in every column. Per-iteration fingerprints are only
regression checks. Never use these fingerprints to remove finalists.
