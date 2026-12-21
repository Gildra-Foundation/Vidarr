# Rotation experiments

Offline only. Never copy these probes into a serving binary. Keep traces in a
private temporary directory. They contain per-fight measurements.

## Record before changing either engine

Use the engine revisions, patches and build options in the DEV images at
3b5d01d4fa. Use disposable source copies. For Forever run
`python3 instrument.py forever /tmp/forever` from this directory, then build
the serial gildra-probe scorer as usual with the auction PGO profile. For
Retail apply infra/simc/auction-capture.patch first and run
`python3 instrument.py retail /tmp/simc/engine`. Include this directory in
the compiler header path. Keep the uninstrumented release build separate
for timings. Use the same profile files and one simulation thread throughout.

Run these from this directory with paths to the test builds and profiles.

```sh
python3 -B -m unittest discover
python3 -B grid.py "$FOREVER_TRACE" "$PRIVATE/f" --record
python3 -B grid.py "$FOREVER_ORIGINAL" "$PRIVATE/f" --scores-only
python3 -B grid.py "$FOREVER_TRIAL_TRACE" "$PRIVATE/f"
python3 -B grid.py "$RETAIL_TRACE" "$PRIVATE/r" --profiles "$MID2" --record
python3 -B grid.py "$RETAIL_CAPTURE" "$PRIVATE/r" --profiles "$MID2" --scores-only
python3 -B grid.py "$RETAIL_TRIAL_TRACE" "$PRIVATE/r" --profiles "$MID2"
```

Retail capture here means the original with only the sample capture patch.
Use separate new record paths for --smoke. Each grid covers Fury, Fire and
Shadow at three fixed seeds, one and three targets and 32, 100 and 750
iterations. Compare all raw scores, the ordered per-fight fingerprints of
action selections and effects, event timestamps and RNG draws, and the
engine metrics. The fingerprints are diagnostics with possible collisions.
They cannot certify that different builds are equivalent. Forever's two
moments and ordered samples determine its mean and sampling error.

The Go probe assumes one request at a time and the C++ probe assumes the
single-threaded auction protocol. They deliberately do no synchronization.
Use ../paired_resources.py for alternating timing trials without tracing.
