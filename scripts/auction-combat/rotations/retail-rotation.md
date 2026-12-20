# Retail rotation trials

Both experiments use a fresh copy of the control sources. Apply only one
patch at a time with patch -p1 in engine and add this directory to the
compiler include path. Keep the existing optimization rounds. Rebuild
sim/expressions.o and relink with the original objects for paired timing.
Relink with the four diagnostic objects for grid.py. Compile each matching
_test.cpp as C++17 with assertions enabled and run it separately. The
logic test generates 128 trees, checking the leaf sequence as well as the
result. Switching the two exits fails it. Reversing the first two reads
in the chain test also fails, even though pure booleans commute.

The logic patch lowers the remaining logical operators to conditional jumps
after SimC's own last optimization round. The chain patch specializes a
root with two identical consecutive logical operators to a three-input
short circuit. Both retain ownership of the original tree and use the exact
concrete SimC operator types to select the specialization. Every other
expression, including custom class code, runs through its original method.
There is no cross-actor cache or executable input. A new expression receives
a new plan. Effects of skipped branches remain skipped.

Both variants matched the 54 reference traces and all 15,876 samples each.
Use preparation.py with control, trial and MID2 directory to measure SimC
initialization separately. It checks all results at 32 iterations over
five alternating pairs for each of the three specifications. The timer
reports total engine initialization. Final expression optimization during
combat is included only in the overall engine timings.

No integration into the service build. Reverting the trial commit removes
only these offline files.

## Stage timings

Five alternating pairs per row, 12 calls with 100 iterations per call,
Fury and Fire at three seeds and one or three targets. Values are median
and range. RSS is the largest child process per run. These experiments
ran on a shared host with other validation in progress.

| Trial | Wall seconds, control to trial | CPU seconds, control to trial | Peak KiB, control to trial | Wins |
| --- | --- | --- | --- | --- |
| Jumps, initial | 17.221 (14.399–21.400) → 14.834 (12.846–20.926) | 12.616 (11.960–12.840) → 12.472 (11.646–12.927) | 137772 → 137804 | 5 |
| Jumps, retest | 13.416 (11.369–24.907) → 14.876 (10.809–17.783) | 11.872 (11.128–12.294) → 12.180 (10.537–12.399) | 136992 → 137820 | 3 |
| Chain | 15.583 (11.462–18.095) → 14.879 (10.277–17.074) | 12.017 (10.696–12.172) → 12.031 (9.917–12.118) | 137308 → 137648 | 4 |

Median initialization was 20.118 → 21.114 ms for jumps and 20.898 →
20.830 ms for chains. The first 13.86% improvement reversed on retest.
The three-leaf chain gained 4.52% in elapsed time with essentially equal
CPU. Neither demonstrated the required reproducible 5% improvement.
