# Branch dominance with receipt obligations

Run branches.py with the private captures and the rotation decision folder.
A witness must precede the purchase and be feasible, paid, strictly cheaper
and certified to have the same complete combat state. Its gain and uncertainty
are then identical. For a confirmed positive gain the cheaper one wins both
the DPS price tie and the value comparison. Other rows cannot become a
confirmed improvement. Free alternatives do not dominate paid ones on value.
Each price is the original settled complete receipt. No projection of stock
or an unbought partial basket is used.

A branch is counted only if every observed continuation under that base ID
has a witness. In quick mode that certificate only covers the visited
finalists. It is not a bound for unvisited continuations. The decision audit
checks every paired sample and refuses to skip any update of either leader.
Retail requires every single card on these controls. Exact request identity
and price cannot eliminate an independently displayed result.

The 17-slot control covers one group of four. The complete enhanced market
has 52 dominated leaves but no entire multi-leaf branch. These are a subset
of the necklace equivalences already measured. Removing receipts could
change intermediate coverage, price updates or ties. Keep all receipts and
reuse just the fights. Incremental savings over the cache are zero.

Results are [remaining calls, logical finalist fights, covered groups, leaves
in covered groups]. Includes any already-paid prefixes. Five alternating
replay pairs, wall and CPU milliseconds median [min, max], peak process KiB.
The matching table is constructed on a private ledger before measurement.
Tests cover 500 generated markets and six deliberately incorrect rules.

| Case | Base → trial | Base wall | Trial wall | Base CPU | Trial CPU | KiB |
|---|---|---|---|---|---|---:|
| f-cold | [44, 33000, 0, 0] → [40, 30000, 1, 4] | 0.0094 [0.0082, 0.064] | 0.0533 [0.0498, 0.0769] | 0.0096 [0.0083, 0.062] | 0.0541 [0.0503, 0.0775] | 111544 |
| f-quick | [8, 6000, 0, 0] → [5, 3750, 0, 0] | 0.0099 [0.0089, 0.0423] | 0.0608 [0.0605, 0.0743] | 0.0101 [0.0093, 0.0415] | 0.0614 [0.0607, 0.075] | 111544 |
| f-full | [223, 167250, 0, 0] → [171, 128250, 0, 0] | 0.0393 [0.0353, 0.0865] | 0.6242 [0.5671, 0.826] | 0.0396 [0.0355, 0.0851] | 0.6267 [0.5689, 0.8291] | 137572 |
| r-full | [52, 39000, 0, 0] → [52, 39000, 0, 0] | 0.0175 [0.0166, 0.0665] | 0.0263 [0.0256, 6.746] | 0.0178 [0.0167, 0.0654] | 0.0265 [0.0258, 6.749] | 293196 |
| r-paid | [5, 3750, 0, 0] → [5, 3750, 0, 0] | 0.0072 [0.007, 0.0403] | 0.0091 [0.009, 1.079] | 0.0073 [0.0072, 0.0388] | 0.0093 [0.0092, 1.079] | 293196 |
