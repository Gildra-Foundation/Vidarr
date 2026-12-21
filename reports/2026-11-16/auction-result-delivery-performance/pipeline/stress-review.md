# Large response delivery investigation

All rows use the same 24 mechanical effects, 960 actual offer/result rows, 25 native-fixture calls at 1000ms per call, 10ms RTT and 1 MiB/s byte-dependent response delivery. Baseline is pinned b0a977b96. Immediate candidate sources are archived separately from coalesced candidate sources. Three repeats per mode/version. Coalescing uses a single setImmediate notification per job; revisions and durable writes still happen synchronously.

This is actual Client/Jobs/Runner orchestration through a synthetic HTTP fixture, not a live account, real native worker, DOM, socket, or Next route. Identity models raw uncompressed JSON transfer as a worst case. Production required-server-files.json reportedly has compress:true, and Next installs compression middleware. The gzip model sizes each actual JSON body with gzipSync before adding transfer delay; configured compression does not prove the encoding of a live owned response.

| Variant | Mode | POST→done median (range) | First comparison | GET | Changed/empty | Raw response bytes | Encoded response bytes | Duplicate-result GET/bytes | Completed-tail sum |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| baseline-uncompressed | quick | 24.296s (24.283–24.303) | 2.702s | 23 | 13/10 | 9,518,979 | 9,518,979 | 7/2,138,847 | 6.007s |
| immediate-uncompressed | quick | 22.977s (22.918–23.175) | 2.315s | 22 | 22/0 | 10,721,372 | 10,721,372 | 4/2,365,553 | 4.687s |
| coalesced-uncompressed | quick | 22.221s (21.842–22.362) | 2.266s | 21 | 21/0 | 9,851,219 | 9,851,219 | 3/1,495,398 | 3.829s |
| baseline-gzip | quick | 21.622s (21.528–21.666) | 2.587s | 27 | 13/14 | 11,840,519 | 174,200 | 11/4,460,387 | 3.399s |
| coalesced-gzip | quick | 18.328s (18.290–18.485) | 2.158s | 21 | 21/0 | 9,851,219 | 142,494 | 3/1,495,398 | 0.241s |
| baseline-uncompressed | full | 20.664s (20.648–20.754) | 2.704s | 22 | 10/12 | 8,646,041 | 8,646,041 | 9/3,791,423 | 5.680s |
| immediate-uncompressed | full | 21.397s (21.388–21.537) | 2.264s | 20 | 20/0 | 8,202,997 | 8,202,997 | 4/2,362,296 | 6.346s |
| coalesced-uncompressed | full | 21.466s (21.396–21.482) | 2.285s | 20 | 20/0 | 8,202,997 | 8,202,997 | 4/2,362,296 | 6.391s |
| baseline-gzip | full | 20.427s (18.779–21.298) | 2.593s | 27 | 11/16 | 11,793,865 | 173,242 | 14/6,650,288 | 5.268s |
| coalesced-gzip | full | 15.298s (15.297–15.384) | 2.151s | 20 | 20/0 | 8,202,997 | 118,855 | 4/2,362,296 | 0.338s |

Duplicate-result means consecutive GETs for the same job contain an identical non-null result hash, even if job status differs. Per-response ready/delivered times, status, result hashes, byte lengths and every duplicate pair are preserved in stress-comparison.json and raw rows. These distinguish useful computation from retransmission of the same body.

Exact equality passed across every repeated variant for first server candidate, final item IDs/DPS/evaluation, selected loadout, verified/offered count, exhaustive flag, native-fixture call count and precision request fields.

Reproduce with pipeline-phase-benchmark.mjs and the environment documented in report.md; use AUCTION_PIPELINE_REPEATS=3 and the corresponding profile labels. Set AUCTION_PIPELINE_CURRENT_SOURCE_DIR to current-delivery-large-native1000-sources for frozen immediate-wake current, or coalesced-frozen-sources for the coalesced candidate. Set AUCTION_PIPELINE_TRANSFER_ENCODING=gzip for actual compressed-byte delay; default identity preserves the uncompressed worst case.
