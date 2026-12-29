//! Single opening Charge from behind against a +3 target, Live 18428cd.
//! The caller owns opening order, armor and the cap on combined rage.
use super::{equipped::Precombat, rage::Rage, Fury};
use crate::{spell, Error, Op, Stats, Value};

const CAST: u32 = 100;
const IMPACT: u32 = 126664;

impl Fury {
    /// Expected physical damage before armor and one rage grant. No active
    /// Recklessness, Enrage, Avatar, temporary stacks or equipment effects.
    pub(super) fn opening_charge(
        &self,
        race: &str,
        stats: &Precombat,
        main_dps: f64,
    ) -> Result<(f64, Rage), Error> {
        if main_dps == 0.
            || [
                main_dps,
                stats.strength,
                stats.crit,
                stats.damage_versatility,
            ]
            .iter()
            .any(|v| !v.is_finite() || *v < 0.)
        {
            return Err(Error::Stats);
        }
        let critical = self.racial_critical(race)?;

        // sc_warrior.cpp:3363-3395. Both actions use spell 100. Only the
        // child's AP coefficient comes from 126664. Direct modifiers use
        // family flags [257,0,0,0] of 100, excluding Fury's mask 512.
        let cast = spell(CAST).ok_or(Error::Entry)?;
        let grant = cast
            .effects()
            .find(|e| e.effect.index == 2 && e.effect.resource == "rage")
            .ok_or(Error::Entry)?;
        let Value::Number(Op::Resource, points) = grant.evaluate(Stats::default())? else {
            return Err(Error::Entry);
        };
        let rage = Rage::from_points(points)?;

        // action.cpp:2817-2835, sc_enums.hpp:50, player.cpp:5041-5119.
        // No weapon multiplier or off-hand flag, so use default main-hand AP.
        let factor = self.power_factor();
        let ap = (stats.strength * factor + (6. * main_dps).trunc() * factor).round();
        if !ap.is_finite() {
            return Err(Error::Overflow);
        }
        let hit = spell(IMPACT)
            .ok_or(Error::Entry)?
            .effects()
            .find(|e| e.effect.index == 1 && e.raw() == 0.)
            .ok_or(Error::Entry)?;
        let Value::Number(Op::Damage, amount) = hit.evaluate(Stats {
            effective_ap: ap,
            ..Stats::default()
        })?
        else {
            return Err(Error::Entry);
        };

        // action.cpp:679, attack.cpp:106-122,267-315. Spell 100 always
        // passes the miss check. At +3, 7.5% expertise cancels dodge.
        // Only the damaging action receives a critical damage multiplier.
        let damage =
            amount * (1. + stats.damage_versatility) * critical.expected(stats.crit.min(1.));
        if !damage.is_finite() {
            return Err(Error::Overflow);
        }
        Ok((damage, rage))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{armor::Armor, fury::equipped::ItemStats};

    #[test]
    fn elkardia_uses_main_hand_ap_and_the_charge_cast_mask() {
        let build =
            crate::loadout::from_profile(72, include_str!("../../fury-poc/hero.simc")).unwrap();
        let entries: Vec<_> = build
            .active
            .iter()
            .filter(|s| matches!(s.talent().tree, 1..=3))
            .map(|s| (s.talent().entry, s.rank()))
            .collect();
        let fury = Fury::at_level(&entries, 81).unwrap();
        let gear = [ItemStats {
            strength: 277.,
            armor: 404.,
            bonus_armor: 0.,
            ratings: [327., 208., 236., 31.],
        }];
        let stats = fury.precombat("blood_elf", &gear, true).unwrap();
        let (damage, rage) = fury
            .opening_charge("blood_elf", &stats, 21.814189910888672)
            .unwrap();
        assert_eq!(rage.points(), 20.);
        let expected = 0.21 * (540. + 130.) * (1. + stats.crit) * (1. + stats.damage_versatility);
        assert!((damage - expected).abs() < 1e-10);
        assert!((damage * Armor::RAID_81.physical_factor().unwrap() - 122.957615218).abs() < 1e-8);

        let passive = spell(137050).unwrap().effects().next().unwrap();
        assert_eq!(passive.amount_factor(spell(CAST).unwrap(), false), None);
        assert_eq!(
            passive.amount_factor(spell(IMPACT).unwrap(), false),
            Some(1.22)
        );
    }

    #[test]
    fn main_hand_truncation_crit_cap_and_dwarf_bonus() {
        let fury = Fury::new(&[]).unwrap();
        let mut stats = fury.precombat("dwarf", &[], false).unwrap();
        stats.strength = 1000.;
        stats.crit = 1.2;
        stats.damage_versatility = 0.;
        for (dps, ap) in [(99.99, 1599.), (100., 1600.)] {
            let (damage, rage) = fury.opening_charge("dwarf", &stats, dps).unwrap();
            assert!((damage - 0.21 * ap * 2.04).abs() < 1e-10);
            assert_eq!(rage.points(), 20.);
        }
    }

    #[test]
    fn rejects_missing_weapon_invalid_stats_and_unsupported_race() {
        let fury = Fury::at_level(&[], 81).unwrap();
        let stats = fury.precombat("blood_elf", &[], false).unwrap();
        for race in ["orc", "troll", "dark_iron_dwarf", "maghar_orc"] {
            let base = fury.precombat(race, &[], false).unwrap();
            assert_eq!(
                fury.opening_charge(race, &base, 10.).unwrap(),
                fury.opening_charge("pandaren", &base, 10.).unwrap()
            );
        }
        assert_eq!(
            fury.opening_charge("vulpera", &stats, 10.),
            Err(Error::Entry)
        );
        for dps in [0., -1., f64::NAN, f64::INFINITY] {
            assert_eq!(
                fury.opening_charge("blood_elf", &stats, dps),
                Err(Error::Stats)
            );
        }
        assert_eq!(
            fury.opening_charge("blood_elf", &stats, f64::MAX),
            Err(Error::Overflow)
        );
        let check =
            |s: Precombat| assert_eq!(fury.opening_charge("blood_elf", &s, 10.), Err(Error::Stats));
        check(Precombat {
            strength: -1.,
            ..stats
        });
        check(Precombat {
            crit: f64::NAN,
            ..stats
        });
        check(Precombat {
            damage_versatility: f64::INFINITY,
            ..stats
        });
    }
}
