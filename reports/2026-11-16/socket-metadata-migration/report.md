# Socket-proof checkpoint migration

Migration now reconstructs provisional discovery from the normalized persisted `discovery.offers`; production deliberately stores `market.offers=[]`. Coverage remains incomplete until a fresh authorized market check. The first market rebuild is marked separately from the pending search/baseline rebuild, so subsequent verification and process restart retain completed discovery work.

A saved assemble request first obtains a new search and baseline. Full jobs retain their original selection through the existing full-task wrapper. Manual saved assemblies receive exactly one runtime-only recovery continuation, returning to the queue before their ordinary assembly turn. Positive selected IDs, excluded lot IDs and excluded variant keys remain owned server state. Unmigrated assembly without a valid prior search still fails.

Owned recovery durably clears obsolete job results before enqueueing. Failure rolls back the in-memory view and starts no task; retry is idempotent. Search leaderboards, enhancement quotes and old simulation cursors are reset together.

Six new real-process restart cases pass: manual/full × positive/excluded selection, repeated same-ID market verification before baseline across restart, and rejection of ordinary invalid assembly. They execute actual Work/Jobs/Store/Runner with synthetic catalog/account/native transport. The first combined run passed five cases and had a VM Error-prototype mismatch in the last rejection assertion; the targeted corrected test passes. No production traffic or commits were made. Existing durable/API-restart/background regressions also pass 30/30; see existing-regressions.tap. Total 36 unique cases passed.
