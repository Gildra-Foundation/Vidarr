Two simulation threads reduced median native runtime by **40.6%** in three paired offline runs of the bundled public Fury reference. This is a measured opportunity for a separate backend change, not a production speedup already delivered.

| Measurement | 1 thread | 2 threads |
|---|---:|---:|
| Median wall time | 3.505 s | 2.083 s |
| Median native CPU time | 3.384 s | 3.712 s |
| Maximum container memory peak | 100.82 MiB | 98.41 MiB |
| Mean DPS | 276696.41 | 276780.95 |
| DPS standard error | 369.39 | 379.05 |
| Configured iterations | 750 | 750 |
| Reported DPS sample count | 749 | 748 |
| Confidence setting | 95% | 95% |

Each temporary container used the installed production image, **2 CPUs / 2 GiB**, no network, the same public fixture, native action logic, a 120-second single-target fight and `deterministic=1`. Order alternated across pairs. Memory is the container cgroup peak, including report page cache, rather than process RSS. Engine: SimulationCraft 1210-01 at 18428cd. Checked 2026-11-16T17:39:04.174997+00:00.

The same thread configuration produced identical DPS in all three runs. Changing thread count changed the result by about 0.031%, within the combined reported uncertainty. It also changed the reported sample count from 749 to 748; the cause was not independently verified. These observations do **not** establish an identical precision or a drop-in equivalent deterministic result. No iterations were deliberately removed. The test covers one public Fury fixture on a shared host, not the user's character or total auction-search time.

A production change would need a measurement/cache identity that distinguishes thread configuration, compatibility tests for retained searches, and a backend deployment. The fresh-backup gate currently **requires a new verified backup**: database schema 184, latest qualifying backup schema 184, restored 2026-11-14T18:11:12.261051+00:00 (about 47.5 hours old; limit 24 hours). The backup script defaults to its light restore proof; its duration was not measured here. No backup, production worker request, restart, runtime setting change or backend edit was performed.
