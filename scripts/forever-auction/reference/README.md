# Independent game-stat controls

The controls use WoWSims Forever revision `3e8c0ec07c76c20a0ca36284ecfc42a236276aa2` and its embedded item database. The test binary runs one RaidSimRequest per JSON line and returns the complete DPS sample. Its two optional fields on an equipped item add a raw stat only to that occurrence after the simulator resolves its base scaling. Normal equipment, identity, weapon damage, suffix, enchant and effects continue through the upstream simulator. This binary is for offline validation.

Build with Go, Buf and protoc-gen-go on PATH.

```sh
scripts/forever-auction/reference/build.sh "$WOWSIMS_CHECKOUT" "$REFERENCE_BUNDLE"
python3 scripts/forever-auction/reference_calibrate.py "$REFERENCE_BUNDLE" \
  scripts/forever-auction/benchmarks/reference-market-stats.json.gz --check
```

All nine complete RaidSimRequest inputs are frozen in controls.json.gz. These are control characters. Their item data, APL rotations and talents come from the pinned upstream ui/specs directories. Each uses one 120-second target from hunter/dps/defaults.siml with duration variation set to zero. The test clears any starting bonus stats before freezing the requests. Both hands, other occupied slots and the same character's separate bonus-stat field can then be perturbed independently.

| Control | Source under ui/specs |
| --- | --- |
| Balance druid | druid/balance/defaults.siml |
| Marksmanship hunter | hunter/dps/defaults.siml with player fields from builds/mm.siml |
| Retribution paladin | paladin/retribution/defaults.siml with apls/default.apl.siml |
| Shadow priest | priest/dps/defaults.siml |
| Elemental shaman | shaman/elemental/defaults.siml |
| Destruction warlock | warlock/dps/builds/destro.build.json |
| Fury warrior | warrior/dps prebis_fury gear, fury APL, Fury talents and Berserker Stance |
| Combat rogue | rogue/dps sinister gear, default APL, TALENTS_COMBAT_SS |
| Fire mage | mage/dps preraidFire gear, deepFire APL, Fire talents and Mage Armor |

The last three controls use a human character and the class options stored in the frozen requests. Slot numbers use the ItemSlot enum in the pinned common.proto. Player-level slopes use 4 and 14 units on two disjoint 48-fight ranges per step. The slot comparison checks a 4-unit bonus on one 24-fight range and a 14-unit bonus on a second independent range. Every slot result reports how many individual fights exactly matched the player-level bonus, along with the maximum absolute difference. The comparison records genuine differences wherever the engine distinguishes item slots. A flat response on these inputs applies to this encounter and character.

### Two-piece controls

The optional build below adds a separate executable for offline verification. Only that executable removes the two-piece callback of the selected set after the pinned registrations. The normal score executable keeps all effects. Keep the control bundle outside the deployed engine directory.

```sh
scripts/forever-auction/reference/build.sh "$WOWSIMS_CHECKOUT" "$CONTROL_BUNDLE" --set-control
python3 scripts/forever-auction/verify_pair_effects.py --bundle "$CONTROL_BUNDLE" --reports "$out"
```

The mage wears 14626 and 14629. The hunter wears 6473 and 10410. For each profile compare one piece, two pieces, the same gear without the pair effect, restoration via the equivalent stat on the second item, removal via a negative stat on the intact pair and removal of the item. The 750 individual samples must agree for each equivalent pair. Only the difference between identical equipment with and without the callback isolates the bonus. The screenshots and total improvement describe the whole swap.

### Bonus armor

Build the offline stat probe in a fresh directory. It uses ComputeStats on the same nine profiles and the same pinned upstream revision. Run after building the native drop report.

```sh
scripts/forever-auction/reference/build.sh "$WOWSIMS_CHECKOUT" "$STAT_BUNDLE" --stat-control
python3 scripts/forever-auction/verify_bonus_armor.py --bundle "$STAT_BUNDLE" --native "$FOREVER_NATIVE_BUNDLE" --database "$FOREVER_DATABASE" --reports "$out"
```

For each legal placement remove exactly the listed bonus armor, then separately remove the same amount of regular armor. Compare the change in final armor against an independent native slot probe. Only positive matching effects proceed to the offline probe of the complete item and its separate stat vector. The resulting evidence applies to the tested presets and positions only. It never changes the shipped catalog.

### Bonuses against a creature type

Build the optional control in its own directory. The regular scorer and the set comparator do not include the control hook.

```sh
scripts/forever-auction/reference/build.sh "$WOWSIMS_CHECKOUT" "$MOB_BUNDLE" --mob-control
python3 scripts/forever-auction/verify_mob_effects.py --bundle "$MOB_BUNDLE" --native "$FOREVER_NATIVE_BUNDLE" --database "$FOREVER_DATABASE" --report "$out/forever-mob-reference.json"
```

For each of 11 drops, a fresh process removes only its versus-creature row. All 66 eligible preset placements are measured for 750 seeds against a dragonkin and again against the matching creature. The third matching-target run injects the stated stats through the ordinary player channel. Any sample mismatch disqualifies that placement from the active bonus conversion. A match with no observed damage effect is recorded separately from a positive increase.
