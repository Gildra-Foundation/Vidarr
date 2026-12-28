//! Deterministic ordering for static gear at a fixed build and target.
//! A single Enrage snapshot and a continuous rage balance avoid constructing
//! any rotation tables or sampling group outcomes.
use super::{
    analytical::Failure, auto_attacks::Active, equipped::ItemStats, rampage::RampageState,
    thunder::ThunderState, Fury, Strike,
};
use crate::{critical::CriticalDamage, stock::Weapon, Error};

// One Bloodthirst every three GCDs. Rampage displaces one Raging Blow,
// so its marginal cost includes the rage that displaced strike would earn.
fn rates(gcds: f64, white: f64, blood: f64, blow: f64, cost: f64) -> [f64; 3] {
    let b = gcds / 3.;
    let free = gcds - b;
    let p = ((white + b * blood + free * blow) / (cost + blow)).min(free);
    [b, free - p, p]
}

impl Fury {
    /// Higher scores get earlier consideration. This is a pre-armor ordering
    /// heuristic, never a DPS prediction, a pruning bound or a legality check.
    /// Assumes Enrage and sufficient Blow charges. Keeps the expected Rampage
    /// refund, omits rage overflow, temporary procs, cooldown windows, bleeds,
    /// other attacks and item effects. Recheck finalists with the full model.
    pub fn static_priority(
        &self,
        race: &str,
        items: &[ItemStats],
        full_plate: bool,
        weapons: [&Weapon; 2],
    ) -> Result<f64, Failure> {
        if [112261, 112265, 112277]
            .iter()
            .any(|&id| self.entry(id).is_none())
        {
            return Err(Error::Entry.into());
        }
        let (stats, raw) = self.precombat_with_berserk(race, items, full_plate, 0)?;
        let critical = if self.race_id(race)? == 3 {
            CriticalDamage::mountain()
        } else {
            CriticalDamage::default()
        };
        let active = Active {
            enraged: true,
            berserker_stance: self.entry(112182).is_some(),
            ..Default::default()
        };
        let white = self.auto_attacks(race, &stats, weapons, active)?;
        let dps = weapons.map(|w| w.dps);
        let strikes = self.strike_terms(race, &stats, dps)?;
        let rampage = self.rampage(
            &stats,
            dps,
            critical,
            RampageState {
                strength_before_floor: Some(raw),
                ..Default::default()
            },
        )?;
        // Thorim's Might buffs both physical hands even when no bolt procs.
        let thorim = if self.entry(118834).is_some() {
            self.lightning_strikes(
                &stats,
                dps,
                critical,
                ThunderState {
                    enraged: true,
                    ..Default::default()
                },
            )?
            .raging_blow_multiplier
        } else {
            1.
        };
        let speed = self
            .haste_rules()?
            .speed(&stats, active, Default::default())?;
        let gcd_ms = (strikes.gcd_ms as f64 * speed.attack_haste)
            .max(750.)
            .trunc();
        let rage = self.rage_rules(false)?;
        let [b, r, p] = rates(
            1000. / gcd_ms,
            white.rage_per_second(),
            rage.strike(Strike::Bloodthirst)?.points(),
            rage.strike(Strike::RagingBlow)?.points(),
            rampage.cost - rampage.refund_chance * rampage.refund,
        );
        // rb_mean and the Rampage hits already include their critical means.
        let bt = strikes.bt_hit[1] * (1. + strikes.bt_crit * (strikes.bt_critical_factor - 1.));
        let score =
            white.dps() + b * bt + r * strikes.rb_mean[1] * thorim + p * rampage.expected_damage();
        if !score.is_finite() || score <= 0. {
            return Err(Error::Stats.into());
        }
        Ok(score)
    }
}

impl super::rotation::hybrid::Candidate<'_> {
    /// All rows must use the same build and external conditions for scores
    /// to be comparable. Gear may vary, including both weapons. No RNG,
    /// horizon, measured action frequencies or external weights are needed.
    pub fn static_priorities(inputs: &[Self], workers: usize) -> Result<Vec<f64>, Failure> {
        let n = std::num::NonZeroUsize::new(workers).ok_or(Error::Stats)?;
        let mut scores = Vec::with_capacity(inputs.len());
        crate::markov::parallel::ordered(
            inputs.len(),
            n,
            |i| {
                let c = inputs[i];
                c.build
                    .static_priority(c.race, c.items, c.full_plate, c.weapons)
            },
            |_, score| scores.push(score),
        )?;
        Ok(scores)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const HAND: Weapon = Weapon {
        min: 300.,
        max: 420.,
        speed: 3.6,
        dps: 100.,
    };

    #[test]
    fn marginal_cost_balances_generators_and_caps_spenders() {
        let [b, r, p] = rates(0.9, 8., 12., 10., 75.);
        assert!((b + r + p - 0.9).abs() < 1e-12);
        assert!((b * 12. + r * 10. + 8. - p * 75.).abs() < 1e-12);
        assert_eq!(rates(3., 1_000., 12., 10., 75.), [1., 0., 2.]);
    }

    #[test]
    fn all_four_races_use_their_own_rating_conversion_once() {
        for (race, level) in [
            ("blood_elf", 81),
            ("dwarf", 90),
            ("pandaren", 90),
            ("human", 90),
        ] {
            let f = Fury::at_level(
                &[
                    (112261, 1),
                    (112265, 1),
                    (112277, 1),
                    (137004, 1),
                    (112216, 1),
                ],
                level,
            )
            .unwrap();
            let gear = ItemStats {
                strength: 205.,
                ratings: [120., 150., 160., 0.],
                ..Default::default()
            };
            let extra = ItemStats {
                ratings: [0., 0., 0., 250.],
                ..Default::default()
            };
            let score =
                |items: &[ItemStats]| f.static_priority(race, items, true, [&HAND; 2]).unwrap();
            let base = score(&[gear]);
            let boosted = score(&[gear, extra]);
            let stats = f.precombat(race, &[gear, extra], true).unwrap();
            assert!(boosted > base);
            assert!((boosted / base - 1. - stats.damage_versatility).abs() < 1e-12);
        }
    }

    #[test]
    fn main_and_off_hand_upgrades_are_distinct_and_invalid_inputs_fail() {
        let f = Fury::new(&[
            (112261, 1),
            (112265, 1),
            (112277, 1),
            (117400, 1),
            (118834, 1),
        ])
        .unwrap();
        let better = Weapon {
            min: 400.,
            max: 500.,
            speed: 3.6,
            dps: 125.,
        };
        let base = f.static_priority("dwarf", &[], false, [&HAND; 2]).unwrap();
        let off = f
            .static_priority("dwarf", &[], false, [&HAND, &better])
            .unwrap();
        let main = f
            .static_priority("dwarf", &[], false, [&better, &HAND])
            .unwrap();
        assert!(main > off && off > base);
        let bad = Weapon { dps: 0., ..HAND };
        assert!(f
            .static_priority("dwarf", &[], false, [&HAND, &bad])
            .is_err());
        assert!(f
            .static_priority("blood_elf", &[], false, [&HAND; 2])
            .is_err());
        let bad_stats = ItemStats {
            strength: -1.,
            ..Default::default()
        };
        assert!(f
            .static_priority("dwarf", &[bad_stats], false, [&HAND; 2])
            .is_err());
        assert!(Fury::new(&[])
            .unwrap()
            .static_priority("dwarf", &[], false, [&HAND; 2])
            .is_err());
    }
}
