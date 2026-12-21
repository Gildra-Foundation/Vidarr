# Retail base readiness checks

Both experiments leave virtual readiness overrides intact. They change only
the two pure checks at the start of action_t::ready. No bypass of actor skill,
target selection, random decisions, resource checks, charge handling or class
callbacks. Never assume a blocked cooldown stays blocked across a subsequent
event. An internal deadline in the future rules out the action immediately.
Read effective cooldown tolerance only for a not-yet-ready action-bound timer
with a player. A different simulation pointer uses the original check.

Apply queue.patch with available.hpp on the include path or guard.patch
alone in engine. The guard variant uses the original queue function when
the timer is down. Rebuild action/action.o in release and trace builds.
Compile available_test.cpp with C++17 and assertions enabled. Both closed
boundary mutations and ignoring the owner flag failed. All 54 cases and
15,876 samples matched per prototype.

In a separate counting build increment calls at entry to the base check
and rejections on its two timer exits. Both observed 880,705 rejections
on 3,240,676 entries at seed 3241701 over three specs, two target counts
and 100 iterations. These are existing rejection opportunities, not
additional fights removed. All trials retain 12 calls and 1,200 iterations
per timing run of paired_resources.py.

| Trial | Wall seconds, median (range) | CPU seconds, median (range) | Peak KiB | Wins |
| --- | --- | --- | --- | --- |
| Direct queue | 8.155 (7.500–8.415) → 7.453 (7.396–7.648) | 7.939 (7.492–8.341) → 7.443 (7.366–7.528) | 137268 → 137352 | 5/5 |
| Guard | 8.252 (7.072–8.935) → 7.721 (7.534–8.284) | 8.177 (7.063–8.687) → 7.656 (7.519–8.260) | 137024 → 137856 | 3/5 |
| Direct queue with release BOLT | 7.748 (7.121–8.138) → 7.571 (7.166–8.317) | 7.566 (7.093–7.858) → 7.503 (7.146–8.260) | 133620 → 133708 | 3/5 |

The 8.61% elapsed advantage shrank to 2.28% with both sides using the
release BOLT workflow trained on five profiles. The other variant gained
6.44% but missed the win threshold. Keep both out of the service build.
