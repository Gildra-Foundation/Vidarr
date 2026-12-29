//! Deterministic ordering for static gear at a fixed build and target.
//! Both estimators weight known racial windows without sampling trajectories.
use super::{
    analytical::{Failure, StrikeTerms},
    auto_attacks::Active,
    equipped::{ItemStats, Precombat},
    racial::RacialAction,
    rampage::{Rampage, RampageState},
    thunder::ThunderState,
    Fury, Strike,
};
use crate::{stock::Weapon, Error};

mod enrage;

// One Bloodthirst every three GCDs. Rampage displaces one Raging Blow,
// so its marginal cost includes the rage that displaced strike would earn.
fn rates(gcds: f64, white: f64, blood: f64, blow: f64, cost: f64) -> [f64; 3] {
    let b = gcds / 3.;
    let free = gcds - b;
    let p = ((white + b * blood + free * blow) / (cost + blow)).min(free);
    [b, free - p, p]
}

impl Fury {
    // Keep the 120 s screening assumption separate from actual rotation time.
    // One early activation. Each mutually exclusive effect lasts the full window.
    // These are means of the *scores*. Averaging AP or haste first can change
    // integer hit damage, both swing periods and the Enrage timer distribution.
    fn window_priority(
        &self,
        race: &str,
        items: &[ItemStats],
        full_plate: bool,
        weapons: [&Weapon; 2],
        mut score: impl FnMut(&Precombat, &StrikeTerms, &Rampage, f64) -> Result<f64, Failure>,
    ) -> Result<f64, Failure> {
        if [112261, 112265, 112277]
            .iter()
            .any(|&id| self.entry(id).is_none())
        {
            return Err(Error::Entry.into());
        }
        let (stats, raw) = self.precombat_with_berserk(race, items, full_plate, 0)?;
        let critical = self.racial_critical(race)?;
        let dps = weapons.map(|w| w.dps);
        let terms = |stats: &Precombat, raw| -> Result<_, Failure> {
            let strikes = self.strike_terms(race, stats, dps)?;
            let hits = self.rampage(
                stats,
                dps,
                critical,
                RampageState {
                    strength_before_floor: Some(raw),
                    ..Default::default()
                },
            )?;
            Ok((strikes, hits))
        };
        let (strikes, rampage) = terms(&stats, raw)?;
        // Thorim's physical multiplier is independent of the racial snapshot.
        let thorim = if self.entry(118834).is_some() {
            self.lightning_strikes(&stats, dps, critical, ThunderState::default())?
                .raging_blow_multiplier
        } else {
            1.
        };
        let normal = score(&stats, &strikes, &rampage, thorim)?;
        let racial = RacialAction::for_race(race);
        let outcomes = racial.outcomes();
        if outcomes == 0 || (racial == RacialAction::Berserking && self.entry(112281).is_none()) {
            return Ok(normal);
        }
        let mut boosted = 0.;
        for slot in 1..=outcomes {
            let (active, raw) = self.precombat_effect(race, items, full_plate, 0, slot)?;
            let value = match racial {
                // Both haste effects leave per-hit damage unchanged. The scorer
                // rebuilds GCD and swing intervals from the active snapshot.
                RacialAction::Berserking => score(&active, &strikes, &rampage, thorim)?,
                RacialAction::AncestralCall if active.attack_haste != stats.attack_haste => {
                    score(&active, &strikes, &rampage, thorim)?
                }
                RacialAction::BloodFury => {
                    let direct = self.strike_terms(race, &active, dps)?;
                    let mut hits =
                        self.rampage_terms(&active, dps, critical, RampageState::default(), true)?;
                    if self.entry(137004).is_some() {
                        // Only strength gets the stack after the first strike.
                        // Blood Fury adds flat AP after strength, before 134033.
                        let (stack, _) = self.precombat_effect(race, items, full_plate, 1, slot)?;
                        let later = self.rampage_terms(
                            &stack,
                            dps,
                            critical,
                            RampageState::default(),
                            true,
                        )?;
                        hits.damage[1..].copy_from_slice(&later.damage[1..]);
                    }
                    score(&active, &direct, &hits, thorim)?
                }
                RacialAction::Fireblood | RacialAction::AncestralCall => {
                    // Fireblood strength participates in plate and Berserk.
                    // Crit, mastery and versatility also affect Rampage itself.
                    let (direct, hits) = terms(&active, raw)?;
                    score(&active, &direct, &hits, thorim)?
                }
                RacialAction::None => return Err(Error::Entry.into()),
            };
            // Ancestral Call chooses one of two ratings with equal probability.
            boosted += value / outcomes as f64;
        }
        Ok(normal + (boosted - normal) * (racial.duration_ms() as f64 / 120_000.))
    }

    /// Higher scores get earlier consideration. This is a pre-armor ordering
    /// heuristic, never a DPS prediction, a pruning bound or a legality check.
    /// Assumes Enrage and sufficient Blow charges. Keeps the expected Rampage
    /// refund and racial exposures. Omits overflow, temporary procs, bleeds,
    /// other attacks and item effects. Recheck finalists with the full model.
    pub fn static_priority(
        &self,
        race: &str,
        items: &[ItemStats],
        full_plate: bool,
        weapons: [&Weapon; 2],
    ) -> Result<f64, Failure> {
        self.window_priority(
            race,
            items,
            full_plate,
            weapons,
            |stats, strikes, rampage, thorim| {
                let active = Active {
                    enraged: true,
                    berserker_stance: self.entry(112182).is_some(),
                    ..Default::default()
                };
                let white = self.auto_attacks(race, stats, weapons, active)?;
                let speed = self
                    .haste_rules()?
                    .speed(stats, active, Default::default())?;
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
                let bt =
                    strikes.bt_hit[1] * (1. + strikes.bt_crit * (strikes.bt_critical_factor - 1.));
                let rb = strikes.rb_mean[1];
                let spender = rampage.expected_damage();
                let score = white.dps() + b * bt + r * rb * thorim + p * spender;
                if !score.is_finite() || score <= 0. {
                    return Err(Error::Stats.into());
                }
                Ok(score)
            },
        )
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
mod windows;

#[cfg(test)]
mod tests {
    use super::*;
    use crate::critical::CriticalDamage;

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
    fn implied_rampage_count_balances_a_three_gcd_block() {
        // With no Frenzied Enrage or temporary haste the strike clock is
        // the hasted GCD. Invert the score instead of repeating rates().
        let f = Fury::new(&[
            (112261, 1),
            (112265, 1),
            (112277, 1),
            (112216, 1),
            (117400, 1),
            (118834, 1),
        ])
        .unwrap();
        let rage = f.rage_rules(false).unwrap();
        let crit = CriticalDamage::mountain();
        let dps = [HAND.dps; 2];
        for haste in [0., 50., 180., 350.] {
            let items = [ItemStats {
                strength: 205.,
                ratings: [120., haste, 160., 50.],
                ..Default::default()
            }];
            let stats = f.precombat("dwarf", &items, true).unwrap();
            let strikes = f.strike_terms("dwarf", &stats, dps).unwrap();
            let seconds = 3. * strikes.hasted_gcd_ms as f64 / 1000.;
            let autos = f
                .auto_attacks(
                    "dwarf",
                    &stats,
                    [&HAND; 2],
                    Active {
                        enraged: true,
                        ..Default::default()
                    },
                )
                .unwrap();
            let bt = strikes.bt_hit[1] * (1. - strikes.bt_crit)
                + strikes.bt_hit[1] * strikes.bt_critical_factor * strikes.bt_crit;
            let thorim = f
                .lightning_strikes(
                    &stats,
                    dps,
                    crit,
                    ThunderState {
                        enraged: true,
                        ..Default::default()
                    },
                )
                .unwrap();
            let rb = strikes.rb_mean[1] * thorim.raging_blow_multiplier;
            let rampage = f
                .rampage(&stats, dps, crit, RampageState::default())
                .unwrap();
            let score = f
                .static_priority("dwarf", &items, true, [&HAND; 2])
                .unwrap();
            let net = seconds * (score - autos.main.dps() - autos.off.dps()) - bt;
            // Each Rampage replaces exactly one of two Raging Blows.
            let count = (net - 2. * rb) / (rampage.damage.iter().sum::<f64>() - rb);
            assert!(0. < count && count < 2.);
            let produced = seconds * autos.rage_per_second()
                + rage.strike(Strike::Bloodthirst).unwrap().points()
                + (2. - count) * rage.strike(Strike::RagingBlow).unwrap().points();
            let spent = rampage
                .outcomes()
                .iter()
                .map(|o| count * o.probability * (rampage.cost - o.refund))
                .sum::<f64>();
            assert!(
                (produced - spent).abs() < 1e-9,
                "{haste}: {produced} != {spent}"
            );
        }
    }

    #[test]
    fn racial_versatility_and_rating_conversion_apply_once() {
        for level in [81, 90] {
            for race in [
                "blood_elf",
                "dwarf",
                "pandaren",
                "human",
                "worgen",
                "tauren",
                "goblin",
                "highmountain_tauren",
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
                let intrinsic = if race == "highmountain_tauren" {
                    0.01
                } else {
                    0.
                };
                assert!(
                    (boosted / base - (1. + stats.damage_versatility) / (1. + intrinsic)).abs()
                        < 1e-12
                );
            }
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
            .static_priority("vulpera", &[], false, [&HAND; 2])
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
