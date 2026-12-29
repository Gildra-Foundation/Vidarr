//! An unresolved loadout cannot be scored. An importer supplies one checked
//! piece per changed slot, without changing the level, talents or race.
use super::{Character, Gear, Hand, Issue, ItemStats, StaticProfile, Weapon, SLOT_NAMES};

/// The importer verifies eligibility, armor type, handedness, independent
/// stock and absence of effects. An ordinary piece replaces the entire old
/// contribution, including any enhancements in the original slot.
pub struct Piece {
    /// Strength, base armor, critical strike, haste, mastery and versatility.
    pub stats: [u32; 6],
    pub weapon: Option<Weapon>,
}

pub struct ProfileInput {
    pub(super) character: Character,
    pub(super) previous: Option<Gear>,
    pub(super) pending: Vec<(&'static str, String)>,
}

impl ProfileInput {
    pub fn identity(&self) -> (&'static str, u8) {
        (self.character.race, self.character.build.level())
    }

    pub fn excluded_omnium(&self) -> &[(u32, u8)] {
        &self.character.omnium
    }

    pub fn changes(&self) -> impl ExactSizeIterator<Item = (&'static str, &str)> {
        self.pending
            .iter()
            .map(|(slot, text)| (*slot, text.as_str()))
    }

    /// The actor is moved out only when every required substitution has
    /// succeeded. A missing row never falls back to the control fixture.
    pub fn resolve(
        self,
        mut verified: impl FnMut(&'static str, &str) -> Option<Piece>,
    ) -> Result<StaticProfile, Issue> {
        let Self {
            character,
            previous,
            pending,
        } = self;
        // A fresh actor starts with no stats and no weapon defaults.
        // Its importer must verify plate for each required armor slot.
        let independent = previous.is_none();
        let (mut allocations, mut stats, mut hands, previous_plate) = match previous {
            Some(gear) if pending.is_empty() => return Ok(StaticProfile { character, gear }),
            Some(gear) => (
                gear.allocations,
                gear.stats[0],
                gear.weapons.map(Some),
                Some(gear.full_plate),
            ),
            None => ([None; 16], ItemStats::default(), [None, None], None),
        };
        for (slot, text) in pending {
            let item = verified(slot, &text).ok_or(Issue::Mismatch(slot))?;
            let i = SLOT_NAMES
                .iter()
                .position(|&s| s == slot)
                .ok_or(Issue::Mismatch(slot))?;
            let old = if independent {
                [0; 7]
            } else {
                allocations[i].ok_or(Issue::Mismatch(slot))?
            };
            match (slot, item.weapon) {
                ("main_hand", Some(w)) => hands[0] = Some(Hand::Owned(w)),
                ("off_hand", Some(w)) => hands[1] = Some(Hand::Owned(w)),
                ("main_hand" | "off_hand", None) | (_, Some(_)) => {
                    return Err(Issue::Mismatch(slot))
                }
                _ => (),
            }
            let delta = |j: usize| f64::from(item.stats[j]) - f64::from(old[j]);
            stats.strength += delta(0);
            stats.armor += delta(1);
            stats.bonus_armor -= f64::from(old[6]);
            for (j, r) in stats.ratings.iter_mut().enumerate() {
                *r += delta(j + 2);
            }
            let [s, a, c, h, m, v] = item.stats;
            allocations[i] = Some([s, a, c, h, m, v, 0]);
        }
        // The resolver attests the armor class. Grant specialization only
        // after every armor slot has an accepted physical piece.
        let full_plate = previous_plate.unwrap_or_else(|| {
            SLOT_NAMES
                .iter()
                .zip(&allocations)
                .filter(|(slot, _)| {
                    matches!(
                        **slot,
                        "head"
                            | "shoulders"
                            | "chest"
                            | "wrists"
                            | "hands"
                            | "waist"
                            | "legs"
                            | "feet"
                    )
                })
                .all(|(_, allocation)| allocation.is_some())
        });
        let [main, off] = hands;
        let actor = StaticProfile {
            character,
            gear: Gear {
                allocations,
                stats: [stats],
                full_plate,
                weapons: [
                    main.ok_or(Issue::Mismatch("main_hand"))?,
                    off.ok_or(Issue::Mismatch("off_hand"))?,
                ],
            },
        };
        let c = actor.candidate();
        c.build
            .static_priority(c.race, c.items, c.full_plate, c.weapons)
            .map_err(Issue::Mechanics)?;
        Ok(actor)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        fury::{profile::Control, tree::MID},
        stock::profile,
    };
    use std::fmt::Write;

    const HERO: &str = include_str!("../../../fury-poc/hero.simc");
    fn item(n: u32, hand: bool) -> Piece {
        Piece {
            stats: [n, n + 1, n + 2, n + 3, n + 4, n + 5],
            weapon: hand.then(|| Weapon {
                min: n.into(),
                max: (n + 2).into(),
                speed: 3.2,
                dps: f64::from(n + 1) / 3.2,
            }),
        }
    }

    #[test]
    fn a_partial_or_invalid_resolution_cannot_score() {
        let control = Control::Elkardia;
        let change = HERO
            .replace("head=", "head=changed-")
            .replace("main_hand=", "main_hand=changed-");
        assert!(control.load_static(&change).is_err());
        let parse = || control.prepare_profile(&change).unwrap();
        assert_eq!(parse().identity(), ("blood_elf", 81));
        assert_eq!(
            parse().changes().map(|(slot, _)| slot).collect::<Vec<_>>(),
            ["head", "main_hand"]
        );
        for (fail, kind) in [
            ("head", false),
            ("main_hand", false),
            ("head", true),
            ("main_hand", true),
        ] {
            let err = parse()
                .resolve(|slot, text| {
                    assert!(text.starts_with("changed-"));
                    if slot == fail {
                        kind.then(|| item(32, slot == "head"))
                    } else {
                        Some(item(41, slot == "main_hand"))
                    }
                })
                .err();
            assert_eq!(err, Some(Issue::Mismatch(fail)));
        }
        let issue = parse()
            .resolve(|slot, _| {
                let mut r = item(88, slot == "main_hand");
                if let Some(w) = &mut r.weapon {
                    w.dps = f64::NAN;
                }
                Some(r)
            })
            .err();
        assert!(matches!(issue, Some(Issue::Mechanics(_))));
        for bad in [
            change.replace("level=81", "level=90"),
            format!("{change}\ndps=33"),
            format!("{change}\nhead=1"),
        ] {
            assert!(control.prepare_profile(&bad).is_err());
        }
    }

    #[test]
    fn a_new_baseline_is_replaced_once_and_retains_the_other_hand() {
        let text = format!(
            "{}\nomnium_talents=136822:1",
            HERO.replace("head=", "head=test")
                .replace("off_hand=", "off_hand=test")
        );
        let p = Control::Elkardia.prepare_profile(&text).unwrap();
        assert_eq!(p.excluded_omnium(), [(136822, 1)]);
        let new = p
            .resolve(|slot, _| {
                Some(if slot == "head" {
                    item(11, false)
                } else {
                    item(46, true)
                })
            })
            .unwrap();
        assert_eq!(new.plain_slot("head"), Some(item(11, false).stats));
        assert_eq!(new.plain_slot("off_hand"), Some(item(46, true).stats));
        let c = new.candidate();
        assert_eq!(c.weapons.map(|w| w.min), [54., 46.]);
        assert_eq!(c.weapons.map(|w| w.speed), [3.6, 3.2]);
        assert_eq!(c.items[0].strength, 277. - 22. - 26. + 11. + 46.);
        assert_eq!(new.excluded_omnium(), [(136822, 1)]);
    }

    #[test]
    fn arbitrary_subsets_reconstruct_every_slot_and_stat_column() {
        let mut seed = 0x5d651u32;
        for (control, race, name) in [
            (Control::Mid1, "pandaren", "MID1_Warrior_Fury"),
            (Control::Mid2, "dwarf", "MID2_Warrior_Fury"),
        ] {
            let stock = profile(name).unwrap();
            for run in 0..96 {
                seed = seed.wrapping_mul(1664525).wrapping_add(1013904223);
                let mask = match run {
                    0 => 0,
                    1 => 65535,
                    2..=17 => 1 << (run - 2),
                    _ => seed >> 16,
                };
                let mut text =
                    format!("warrior={name}\nlevel=90\nrace={race}\nspec=fury\ntalents={MID}\n");
                let mut totals = [0u32; 7];
                let mut hands = [0.; 2];
                for (i, pin) in stock.items.iter().enumerate() {
                    let slot = SLOT_NAMES[i];
                    let addition = if mask & (1 << i) == 0 {
                        writeln!(text, "{slot}={}", pin.encoded).unwrap();
                        if i >= 14 {
                            hands[i - 14] = pin.weapon.as_ref().unwrap().min;
                        }
                        [0, 36, 27, 28, 29, 30, 37].map(|j| u32::try_from(pin.stats[j]).unwrap())
                    } else {
                        let amount = 10 + i as u32 + run;
                        writeln!(text, "{slot}=test_{amount}").unwrap();
                        if i >= 14 {
                            hands[i - 14] = amount.into();
                        }
                        let [s, a, c, h, m, v] = item(amount, false).stats;
                        [s, a, c, h, m, v, 0]
                    };
                    for (dst, n) in totals.iter_mut().zip(addition) {
                        *dst += n;
                    }
                }
                let pending = control.prepare_profile(&text).unwrap();
                assert_eq!(pending.identity(), (race, 90));
                assert_eq!(pending.changes().len(), mask.count_ones() as usize);
                let new = pending
                    .resolve(|slot, text| {
                        Some(item(
                            text.strip_prefix("test_")?.parse().ok()?,
                            matches!(slot, "main_hand" | "off_hand"),
                        ))
                    })
                    .unwrap();
                let c = new.candidate();
                let s = c.items[0];
                let [crit, h, m, v] = s.ratings;
                assert_eq!(
                    [s.strength, s.armor, crit, h, m, v, s.bonus_armor],
                    totals.map(f64::from),
                    "{name} {mask:x}"
                );
                assert_eq!(c.weapons.map(|w| w.min), hands);
                for (i, weapon) in (14..16).zip(c.weapons) {
                    assert_eq!(
                        std::ptr::eq(weapon, stock.items[i].weapon.as_ref().unwrap()),
                        mask & (1 << i) == 0,
                        "{name} {mask:x} hand {i}"
                    );
                }
                assert_eq!(new.plain_slot("legs").is_some(), mask & (1 << 8) != 0);
            }
        }
    }
}
