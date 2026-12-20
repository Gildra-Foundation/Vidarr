# Forever calibration opportunities

Run calibrate_replay.py on the private f-cold control and the pinned
auction scorer. The diagnostic keeps original control order and seeds,
replaces just the four 48-fight feral AP probes with their unchanged
controls on this warrior, and compares all 170 resulting arrays to the
reference. This is a one-stream stage benchmark to isolate physical work.
The actual search still uses two streams. Do not divide these times by two.

| Five alternating pairs | Original | Projection |
|---|---:|---:|
| Physical requests | 170 | 166 |
| Fights | 8160 | 7968 |
| Wall seconds | 34.854 [33.557,40.300] | 33.686 [33.617,38.545] |
| CPU seconds | 34.195 [33.311,39.484] | 33.365 [33.154,37.138] |
| Peak KiB | 112472 [112340,112472] | 112472 [112340,112472] |

The projection won four of five pairs and every observed sample matched.
The gain would be 192 fights or 0.41% of the 17-slot cold control, with
zero additional savings after completed preparation. It assumes there is
no indirect stat lookup by index in the active spells or effects.
The [source scan](dependencies.md) cannot establish that for arbitrary
custom profiles. Keep this prototype isolated. The separate neck cache
also saves a 32-fight market-specific probe after preparation.
