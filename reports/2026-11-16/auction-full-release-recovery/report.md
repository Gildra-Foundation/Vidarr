# Full release recovery readiness

**Verified:** the standard light backup finished successfully at 2026-11-16T20:00:05Z, after 59 min 5 s. The deployment recovery gate now passes for schema 184 with a newly verified archive of 13.50 GiB (manifest `00000000-0000-0000-0000-000000000000`).

All checked production services remain healthy with unchanged start times and restart counters. The current release manifest is unchanged, its immutable images remain available for rollback, and the runner removed its temporary restore container and volume. No deployment, service restart or configuration edit was performed.

The light proof validates the stored archive hash, decrypts and parses the complete archive, restores schema and small-table data, and compares their counts. Large tables are restored empty; this is not a full data restore proof. The standard runner and its existing resource/lock guards were used without changes.

Before starting, the previous verified restore was older than the 24-hour gate. Docker storage had about 295.9 GiB free against a 20.3 GiB standard light-backup requirement. Current free space is 282.1 GiB.

[Final recovery evidence](readiness-final.json) · [Initial readiness](readiness-start.json)

A further health check more than two minutes after completion confirmed unchanged service starts/restart counters and healthy status for all seven checked production services.
