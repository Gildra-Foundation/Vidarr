# Passive necklaces on the Forever auction scorer

This is a narrower rule than equipment.go.txt. The approved input is a
WoWSims DPS warrior with no alternate set or player database. All player
options outside the equipped vector are scanned for any certified item ID.
Even an incidental textual match disables the optimization. Other specs,
other binaries (including raid), unknown suffixes, other slots and enchants
take the ordinary path. Only the combat cache key changes. The first
request always contains actual equipped IDs, and every logical row
is returned to the planner for independent pricing and receipt comparison.

## Scope of the proof

* The binary digest pins the Go source, database, registration order,
  damage rules and patches. Never update this digest based on scores alone.
* certificate_test.go.txt explicitly limits the base IDs on the pinned
  source. For each allowed suffix the generator constructs both items with
  core.NewItem after the auction registrations. It rejects active effects,
  set membership, enchantments, pseudo-stats, area or mob conditions,
  weapon skills and scaling beyond the two fields below. It compares all
  item fields, including random suffix identity, except name, ID, static
  display level and random property points. The resulting complete
  ItemEquipmentBaseStats must be exactly equal before accepting a pair.
* On this source, sim/core/database.go consumes the points in
  ItemEquipmentBaseStats when rounding suffix allocations. The approved
  necklaces have no secondary scaling behavior. The item level is not
  read during combat for these items. No name or ID lookup in the warrior,
  equipped effects, item sets, weapon eligibility or core APL recognizes
  any of the approved necks. Spell numbers matching some item IDs do not
  refer to equipped items. The regular no-swap profile validation still
  applies. Other equipment, slot order, character context, encounter,
  iteration count and RNG settings retain their existing key fields.
* Changing the resolved ID in one slot leaves the same combat inputs and
  consumes the same RNG stream. Neither a projected DPS estimate nor the
  observed sample hashes are used to grant equivalence.

## Checks

Use check_generator.py with the pinned auction Go checkout, matching db.json,
auction.pprof and a fresh output path. The path must be outside Git. This
uses overlays, including three negative controls. check_certificates.py
takes the release scorer and generated file. All 352 mappings agreed on
5632 fights distributed over three seeds and one or three targets. These
are regression checks. They do not prove that a new release is safe.
Run mutate.py for Python negatives and verify_search.py with the matching
private f-* capture followed by the normal forever_control arguments.
Compare the original inputs and result digest as well as each logical
call and every sample. The physical ledger is expected to change.

Run market_grid.py with the pinned auction scorer, database, and enhanced
EU111 snapshot. It keeps all frozen listings of both 12725 necklaces, the
commodity book, original prices and the 4-gold limit. It empties the neck,
then exhausts the three legal choices with the release Rust library and
real WoWSims. Two searches per cell compare the gate off and on. Seeds
3241701–3, one and three targets and 120 s were used on Fury, Fire and
Shadow. All 18 cells matched logical order, per-fight values, errors,
leaders and receipts. Fury spent 1500 instead of 2250 in every cell.
Fire and Shadow stayed at 2250 each. These are deliberately narrow
regression controls, not additional full-auction timings.
