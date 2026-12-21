# Passive neck control, offline only

Scope is one audited, static Fury profile, one fixed scorer release and one
private EU111 control. Do not copy this rule into the service. In particular
this is not evidence that an unrecognized item ID or a different specialization
has no item-dependent behavior.

Two different necklaces with suffix 12725 were present in four otherwise
identical pairs. Check neck.go.txt and neck_test.go.txt as Go overlays in
cmd/gildra-probe with the .txt removed. Use the same with_db, PGO and module
options as the control. After sim.RegisterAll neither item has a registered
effect, item spell, set, enchant, pseudo-stat or secondary scaling entry.
NewItem resolves 13 random property points in either case. Scaling contains
only those points and the display level (53 vs 54). The exact base stats and
all other Item fields apart from ID and name agree. Altering suffix identity,
stats, scaling, enchant, set, slot type or pseudo-stats fails the check. A
mutant dropping suffix identity failed TestPassiveNeck.

Inspection of the pinned core/database.go, item_effects.go, warrior code,
APL and the specific requests found no use of those necklace IDs or names
in combat. The normal scaling readers consume points, stats, skills, area
and mob conditions. None consumes this level for these two items. No swap
or user item condition occurs in the control. A universal deployment would
need a versioned audit of all such consumers for each context. Comparing
two scores or two stat vectors alone cannot establish that property.

## Reproduction

Use an isolated private directory with mode 0700. Record the original
decisions with record_decisions.py for Fury quick, empty neck, 10,000 gold
and the 17-slot cold run. Name the private output final-quick. Keep all
arguments and the native library identical on subsequent runs.

1. Run search_control.py with the directory, record and the same control
   arguments to reconstruct requests.json from the prepared native table.
2. Run check_necks.py with the trace scorer, requests.json and final-quick.
   The four pairs matched all 750 seeds, ordered actions, times, random
   streams and sample scores. This regression check supplements the audit.
3. Run pair_control.py with the normal scorer and the same two private
   files. It compares eight 650-fight extensions against four shared ones
   and checks all resulting arrays against the original. This isolates
   work on one scorer. Do not extrapolate its speedup to the whole market.
4. For the end-to-end trials use search_control.py with the directory,
   control or trial and the same original control arguments, alternating
   --once cold and --once prepare. Compare the input and result digests
   against final-quick on all runs. Each decision checks all samples,
   gear, price, prior leaders and the Rust decision. No receipt is removed
   or repriced, and no global cache is used. The output is private.

The eight-request stage took 21.574 s (17.158–30.318) versus 10.476 s
(10.055–12.996) over five alternating pairs, five wins. CPU was 21.311 s
(17.333–27.340) versus 10.498 s (9.995–12.187). Median process high-water
RSS was 88,476 KiB on both sides. Billed iterations dropped from 5,200
to 2,600. Keeping only within-window matches saved three extensions in
an initial end-to-end trial. The subsequent version remembers already
verified rows across windows for this one search only.
