# Adaptive finalist controls

Run rounds.py on the four decision ledgers from rotations/record_decisions.py
and the two r-* full serial controls. real-full and real-quick refer to the
224-configuration enhanced necklace search. final-full is the small enhanced
market and final-quick is the 17-slot control. The original Forever decisions
include both incumbents, receipt tie breaks, native error and significance.
Retail preserves potential peak and efficiency ties, the 95% threshold for
value and every paid single's independent displayed measurement.

New risk experiment: at 100, 200, 350 and 500 take the paired gain plus
four standard errors plus the absolute shift to the second half of the
prefix. Stop only when both incumbents exceed this estimate. Survivors
always use their original 750 measurements. Retail drops warm-up. No
suffix enters the test. This is a retrospective decision audit against
the original incumbents. It cannot change the real planner.

No observed incumbent updates were lost on these ledgers. However, the
Retail test would leave 52 and four published cards incomplete. A hundred
generated winning continuations after negative prefixes all failed the
risk test. Even 500 completed fights do not bound the contribution of the
remaining 250. Exact mode has no such certificate and does the original
work without splitting. Do not enable the risk rule or combine estimated
savings with other projections.

Each result is [logical segments, finalist fights, lost DPS updates, lost
value updates, incomplete cards, stop counts at 100/200/350/500/750].
Counts include the first 100 even where a physical continuation already
reuses them. Risk assumes free continuation for both engines. In particular
this underestimates the cost of restarting SimC. Five alternating decision
replay pairs, wall and CPU milliseconds median [min, max], process peak RSS.

| Case | Base → trial | Base wall | Trial wall | Base CPU | Trial CPU | KiB |
|---|---|---|---|---|---|---:|
| real-full exact | [223, 167250, 0, 0, 0, [0, 0, 0, 0, 223]] → [223, 167250, 0, 0, 0, [0, 0, 0, 0, 223]] | 0.0683 [0.0652, 0.1573] | 0.1242 [0.1135, 0.1339] | 0.0685 [0.0652, 0.156] | 0.1249 [0.1139, 0.1345] | 37824 |
| real-full risk | [223, 167250, 0, 0, 0, [0, 0, 0, 0, 223]] → [344, 40300, 0, 0, 0, [186, 1, 5, 14, 17]] | 0.1568 [0.0772, 0.1908] | 18.95 [10.58, 20.73] | 0.1575 [0.077, 0.1918] | 18.96 [10.58, 20.74] | 37824 |
| real-quick exact | [8, 6000, 0, 0, 0, [0, 0, 0, 0, 8]] → [8, 6000, 0, 0, 0, [0, 0, 0, 0, 8]] | 0.0063 [0.0062, 0.0324] | 0.0081 [0.0078, 0.013] | 0.0064 [0.0063, 0.0313] | 0.0082 [0.0078, 0.0129] | 37824 |
| real-quick risk | [8, 6000, 0, 0, 0, [0, 0, 0, 0, 8]] → [20, 2750, 0, 0, 0, [5, 0, 0, 0, 3]] | 0.0084 [0.0067, 0.0105] | 0.7906 [0.7811, 0.8301] | 0.0085 [0.0068, 0.0104] | 0.7909 [0.7814, 0.8306] | 37824 |
| final-full exact | [30, 22500, 0, 0, 0, [0, 0, 0, 0, 30]] → [30, 22500, 0, 0, 0, [0, 0, 0, 0, 30]] | 0.0121 [0.0119, 0.035] | 0.0184 [0.0182, 0.0223] | 0.0125 [0.0119, 0.0334] | 0.0185 [0.0183, 0.0224] | 37824 |
| final-full risk | [30, 22500, 0, 0, 0, [0, 0, 0, 0, 30]] → [98, 12100, 0, 0, 0, [0, 0, 26, 0, 4]] | 0.0147 [0.0121, 0.0174] | 3.743 [3.56, 3.768] | 0.0148 [0.0122, 0.0172] | 3.743 [3.561, 3.769] | 37824 |
| final-quick exact | [44, 33000, 0, 0, 0, [0, 0, 0, 0, 44]] → [44, 33000, 0, 0, 0, [0, 0, 0, 0, 44]] | 0.0163 [0.0157, 0.045] | 0.0252 [0.025, 0.0291] | 0.0164 [0.0158, 0.0436] | 0.0253 [0.0251, 0.0293] | 37824 |
| final-quick risk | [44, 33000, 0, 0, 0, [0, 0, 0, 0, 44]] → [127, 15250, 0, 0, 0, [2, 20, 8, 9, 5]] | 0.0342 [0.022, 0.0548] | 9.494 [5.433, 9.953] | 0.0345 [0.0218, 0.0549] | 9.497 [5.434, 9.957] | 37824 |
| r-paid exact | [5, 3750, 0, 0, 0, [0, 0, 0, 0, 5]] → [5, 3750, 0, 0, 0, [0, 0, 0, 0, 5]] | 0.0055 [0.0053, 0.0327] | 0.007 [0.0063, 0.0108] | 0.0055 [0.0053, 0.0314] | 0.0071 [0.0063, 0.0109] | 49600 |
| r-paid risk | [5, 3750, 0, 0, 0, [0, 0, 0, 0, 5]] → [9, 1150, 0, 0, 4, [4, 0, 0, 0, 1]] | 0.0064 [0.0059, 0.0102] | 0.3196 [0.3165, 0.3664] | 0.0064 [0.006, 0.01] | 0.3199 [0.3167, 0.3669] | 49600 |
| r-full exact | [52, 39000, 0, 0, 0, [0, 0, 0, 0, 52]] → [52, 39000, 0, 0, 0, [0, 0, 0, 0, 52]] | 0.0185 [0.018, 0.0578] | 0.0292 [0.0288, 0.0335] | 0.0188 [0.0181, 0.0564] | 0.0293 [0.0289, 0.0337] | 267800 |
| r-full risk | [52, 39000, 0, 0, 0, [0, 0, 0, 0, 52]] → [52, 5200, 0, 0, 52, [52, 0, 0, 0, 0]] | 0.0197 [0.0182, 0.024] | 1.097 [1.091, 1.15] | 0.0197 [0.0183, 0.0239] | 1.098 [1.091, 1.15] | 267800 |
