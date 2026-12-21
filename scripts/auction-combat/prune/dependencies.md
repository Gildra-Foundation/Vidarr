# Stat readers

Run probes.py with the pinned auction scorer and private output P/probes.
720 actual calls, 34560 fights, 82.824 s. The three public profiles used
seeds 3241701–3, one and three targets and 48 fights for each of the 39
single +14 probes plus a baseline. Fury responded on ten axes, Fire on
eleven and Shadow on nine. Fire and Shadow respond to MP5 in at least one
case, Fury does not. This cannot justify dropping MP5 globally.

Run dependencies.py P PINNED_WOWSIMS_ROOT. Provide meta-paid and meta-full
from the DEV gear variants endpoint for the paid 750 requests with their
zero-based row index as key, Fury level 90. Rows refer to the private
[captures](../../../docs/reports/auction-combat/2026-12-20-prune-controls.md).

* On SimC 18428cd warrior_t::convert_hybrid_stat converts Spirit and
  AGI_INT to STAT_NONE. The 46 raw entries start at STAT_STRENGTH.
  Removing indices 4 and 5 gives zero additional matches. Removing Agility
  and Intellect as well would merge three more. Those fields pass through
  the default case. No certificate for effects, ID readers or the APL.
* Forever named dependency traversal retains every observed input, including
  spell piercing. The Druid form dependency converts feral AP into attack
  power. No direct reference to that field outside Druid was found in the
  audited roles. Excluding that field alone gives zero extra equipment
  matches. The source scan cannot exclude dynamically selected indices.
* Empirical removal of every unresponsive Fury field would add 104 matches
  in this bounded full control. Just dropping stamina adds 12. Health,
  incoming damage, thresholds, proc and resource consumers remain live
  possibilities. No service code consumes these estimates.

Results are [potential matched requests, fights, unequal traces] against the
projection retaining all stats. Retail diagnostics keep slot and level but
deliberately relax item identity. They are an upper estimate for this filter.
Five alternating pairs, ms median [min, max], process peak RSS in KiB.
| Case | Base → trial | Base wall | Trial wall | Base CPU | Trial CPU | KiB |
|---|---|---|---|---|---|---:|
| retail full[4, 5] | [6, 4500, 0] → [6, 4500, 0] | 0.4454 [0.4429, 0.6186] | 0.4728 [0.4614, 0.5225] | 0.4459 [0.4434, 0.6182] | 0.4736 [0.4622, 0.5233] | 261256 |
| retail full[1, 3, 4, 5] | [6, 4500, 0] → [9, 6750, 0] | 0.4554 [0.4477, 0.4606] | 0.5738 [0.5468, 0.5972] | 0.4559 [0.4483, 0.4611] | 0.5745 [0.5472, 0.5978] | 261256 |
| retail paid[4, 5] | [0, 0, 0] → [0, 0, 0] | 0.0345 [0.0339, 0.0946] | 0.0358 [0.0352, 0.0417] | 0.0347 [0.0341, 0.0938] | 0.0359 [0.0353, 0.0419] | 261256 |
| retail paid[1, 3, 4, 5] | [0, 0, 0] → [0, 0, 0] | 0.0335 [0.0334, 0.0419] | 0.037 [0.0366, 0.0389] | 0.0336 [0.0335, 0.0418] | 0.0371 [0.0367, 0.039] | 261256 |
| coldforms | [12, 3000, 0] → [12, 3000, 0] | 115.2 [94.37, 135.6] | 99.45 [93.93, 120.7] | 114.6 [94.37, 135.6] | 99.42 [93.92, 120.7] | 261256 |
| coldempirical | [12, 3000, 0] → [12, 3000, 0] | 98.63 [97.72, 126] | 106.1 [100.7, 125.6] | 98.63 [97.72, 126] | 106.1 [100.8, 125.6] | 261256 |
| quickforms | [9, 2250, 0] → [9, 2250, 0] | 26.09 [17.03, 28.47] | 22.35 [14.18, 27.77] | 26.09 [17.03, 28.46] | 22.35 [14.18, 27.73] | 261256 |
| quickempirical | [9, 2250, 0] → [9, 2250, 0] | 19.31 [13.91, 28.76] | 27.51 [14.28, 27.8] | 19.29 [13.91, 28.76] | 27.47 [14.28, 27.79] | 261256 |
| fullforms | [85, 63750, 0] → [85, 63750, 0] | 144.1 [132.5, 201.7] | 132.6 [132.2, 175.9] | 144 [132.5, 201.7] | 132.6 [132.2, 175.8] | 261256 |
| fullempirical | [85, 63750, 0] → [189, 141750, 0] | 142.4 [139.9, 180.8] | 135.7 [134.5, 139.6] | 142.3 [139.9, 180.7] | 135.7 [134.5, 139.6] | 261256 |
