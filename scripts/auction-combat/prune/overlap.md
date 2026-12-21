# Same-owner SimC calibration overlap

One foreground request can consume its own already-running calibration.
The active key uses the existing owner, engine and complete validated input.
A busy different request, failed preparation or absent result follows
normal admission. The wait ends with the original preparation (bounded at
12 seconds) or request cancellation. There is no new simulator, queue
permit, cache entry, persistent character data, or cross-owner reuse.
An interrupted or timed-out preparation can still require a fresh run.
This optimization does not apply when the browser cancels preparation
before the foreground request reaches the worker.

Use overlap_test.go.txt as an overlay in backend/internal/rotationlab with
P/r-paid and D/baseline-trace as in the capture protocol. Run TestOverlap
in a fresh process for each side, alternating orders. Use the same private
P/overlap-ref across both versions. The foreground click is issued after
800 iterations in the measured trace. The test compares complete results
including weights, confidence, engine, rating origin and interactions,
excluding only the generated request ID. It counts flushed iterations
including canceled work, unlike final API counters.

| Five paired trials | Original | Join |
|---|---:|---:|
| HTTP requests | 2 | 2 |
| SimC invocations | 2 | 1 |
| Fights | 2500 [2500,2502] | 1700 [1700,1700] |
| Wall from preparation, s | 11.926 [9.860,16.083] | 10.039 [7.208,11.215] |
| Wall from click, s | 8.037 [6.785,10.612] | 5.644 [3.631,6.075] |
| Process CPU including scorer, s | 11.861 [10.111,15.641] | 9.382 [7.413,10.454] |
| Process peak RSS, KiB | 142012 [141960,142360] | 142120 [141776,142144] |

The numbers describe the calibration stage only. The first request had
already started and its client remained connected. Ordinary cold and
already completed preparation have no duplicate at this point. Run
join_mutations.py for the isolated key, admission, and delivery mutations.
