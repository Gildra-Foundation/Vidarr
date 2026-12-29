//! Periodic Enrage timer distribution for the BT / free / free screening policy.
use super::*;

#[derive(Clone, Copy, PartialEq)]
struct EnrageCycle {
    gcd_us: [u64; 2],
    bt_chance: f64,
    bt_crit: f64,
    extension_us: [u64; 2],
    bt_duration_us: u64,
    rampage_duration_us: u64,
    white_rage: [f64; 2],
    bt_rage: f64,
    rb_rage: f64,
    net_cost: f64,
}

#[derive(Default, Debug, Clone, Copy)]
struct EnrageExposure {
    // At cast start. Bloodthirst deals damage before its own Enrage roll.
    active: [f64; 3],
    // After that roll. The buff may expire within this GCD.
    seconds: [f64; 2],
}

impl EnrageCycle {
    // Merge equal residual timers. Sorted keys give deterministic reductions
    // and let us compare two successive distributions at the BT boundary.
    fn advance(
        &self,
        phase: usize,
        q: f64,
        current: &[(u64, f64)],
        next: &mut Vec<(u64, f64)>,
        exposure: &mut EnrageExposure,
    ) {
        next.clear();
        for &(remaining, weight) in current {
            let up = remaining > 0;
            let gcd = self.gcd_us[usize::from(up)];
            if up {
                exposure.active[phase] += weight;
            }
            let mut add = |duration: u64, p: f64| {
                let mass = weight * p;
                if mass == 0. {
                    return;
                }
                let active = duration.min(gcd);
                exposure.seconds[0] += mass * (gcd - active) as f64 * 1e-6;
                exposure.seconds[1] += mass * active as f64 * 1e-6;
                let left = duration - active;
                match next.binary_search_by_key(&left, |&(t, _)| t) {
                    Ok(i) => next[i].1 += mass,
                    Err(i) => next.insert(i, (left, mass)),
                }
            };
            if phase == 0 {
                // Deft Experience can also extend a surviving old buff.
                // A failed roll from zero cannot create one by extension.
                for (i, crit) in [1. - self.bt_crit, self.bt_crit].into_iter().enumerate() {
                    let extra = self.extension_us[i];
                    add(self.bt_duration_us + extra, crit * self.bt_chance);
                    add(
                        if up { remaining + extra } else { 0 },
                        crit * (1. - self.bt_chance),
                    );
                }
            } else {
                add(self.rampage_duration_us, q);
                add(remaining, 1. - q);
            }
        }
    }

    fn solve(&self) -> Result<(EnrageExposure, f64), Failure> {
        // For the current ranks even the longest extension is shorter than
        // a three-GCD cycle at the cap. No unbounded timer accumulation.
        if self.extension_us.into_iter().max().unwrap() >= 3 * self.gcd_us[0].min(self.gcd_us[1]) {
            return Err(Failure::UnsupportedHaste);
        }
        let mut current = vec![(0, 1.)];
        let mut next = Vec::new();
        let mut previous = Vec::new();
        let mut q = 0.;
        // Simultaneous fixed point: BT-boundary timer law and the fraction
        // q of free casts spent on Rampage. Refuse an unconverged score.
        const TOL: f64 = 1e-12;
        for _ in 0..128 {
            previous.clone_from(&current);
            let mut exposure = EnrageExposure::default();
            for phase in 0..3 {
                self.advance(phase, q, &current, &mut next, &mut exposure);
                std::mem::swap(&mut current, &mut next);
            }
            let [down, up] = exposure.seconds;
            let white = down * self.white_rage[0] + up * self.white_rage[1];
            // One Rampage displaces one RB. There are exactly two free slots.
            let target = ((white + self.bt_rage + 2. * self.rb_rage)
                / (2. * (self.net_cost + self.rb_rage)))
                .min(1.);
            if (target - q).abs() <= TOL && previous.len() == current.len() {
                let residual: f64 = previous
                    .iter()
                    .zip(&current)
                    .map(|(&(a, x), &(b, y))| if a == b { (x - y).abs() } else { x + y })
                    .sum();
                if residual <= TOL {
                    return Ok((exposure, q));
                }
            }
            q = target;
        }
        Err(Failure::Chain(
            crate::markov::Error::NonUniqueOrIllConditioned,
        ))
    }
}

impl Fury {
    /// Pre-armor screening score only. Compared with static_priority this
    /// allows Enrage to expire and feeds white rage back into Rampage usage.
    /// The two free slots use the same marginal spend probability, independent
    /// of the current timer. Includes racial exposures. No resource cap, charge
    /// limits, opener, other attacks, bleeds or item effects. Recheck finalists.
    pub fn enrage_priority(
        &self,
        race: &str,
        items: &[ItemStats],
        full_plate: bool,
        weapons: [&Weapon; 2],
    ) -> Result<f64, Failure> {
        // Retain the unbuffed solution even if the first Ancestral Call
        // outcome changes the clocks or Bloodthirst crit. The other rating
        // may only change damage. Keep the cache local to this candidate.
        let mut base = None;
        self.window_priority(
            race,
            items,
            full_plate,
            weapons,
            |stats, strikes, rampage, thorim| {
                let haste = self.haste_rules()?;
                let mut gcd_us = [0; 2];
                let mut white_rage = [0.; 2];
                let mut white_dps = [0.; 2];
                for (i, enraged) in [false, true].into_iter().enumerate() {
                    let active = Active {
                        enraged,
                        berserker_stance: self.entry(112182).is_some(),
                        ..Default::default()
                    };
                    let white = self.auto_attacks(race, stats, weapons, active)?;
                    white_rage[i] = white.rage_per_second();
                    white_dps[i] = white.dps();
                    let speed = haste.speed(stats, active, Default::default())?;
                    gcd_us[i] =
                        (strikes.gcd_ms as f64 * speed.attack_haste).max(750.) as u64 * 1000;
                }
                let rage = self.rage_rules(false)?;
                let cycle = EnrageCycle {
                    gcd_us,
                    bt_chance: strikes.enrage,
                    bt_crit: strikes.bt_crit,
                    extension_us: strikes.extension_us,
                    bt_duration_us: strikes.duration_us,
                    rampage_duration_us: rampage.enrage_ms * 1000,
                    white_rage,
                    bt_rage: rage.strike(Strike::Bloodthirst)?.points(),
                    rb_rage: rage.strike(Strike::RagingBlow)?.points(),
                    net_cost: rampage.cost - rampage.refund_chance * rampage.refund,
                };
                let (exposure, q) = match base {
                    Some((prior, solution)) if cycle == prior => solution,
                    _ => {
                        let solution = cycle.solve()?;
                        base.get_or_insert((cycle, solution));
                        solution
                    }
                };
                let [down, up] = exposure.seconds;
                let [blood, first, second] = exposure.active;
                let mix = |[a, b]: [f64; 2], p: f64| (1. - p) * a + p * b;
                let bt = mix(strikes.bt_hit, blood)
                    * (1. + strikes.bt_crit * (strikes.bt_critical_factor - 1.));
                let rb = thorim * (mix(strikes.rb_mean, first) + mix(strikes.rb_mean, second));
                // Every Rampage hit already includes Enrage and its critical mean.
                let damage = down * white_dps[0]
                    + up * white_dps[1]
                    + bt
                    + (1. - q) * rb
                    + 2. * q * rampage.expected_damage();
                let score = damage / (down + up);
                if !score.is_finite() || score <= 0. {
                    return Err(Error::Stats.into());
                }
                Ok(score)
            },
        )
    }
}

impl crate::fury::rotation::hybrid::Candidate<'_> {
    /// Same input and ordering contract as static_priorities.
    pub fn enrage_priorities(inputs: &[Self], workers: usize) -> Result<Vec<f64>, Failure> {
        let n = std::num::NonZeroUsize::new(workers).ok_or(Error::Stats)?;
        let mut scores = Vec::with_capacity(inputs.len());
        crate::markov::parallel::ordered(
            inputs.len(),
            n,
            |i| {
                let c = inputs[i];
                c.build
                    .enrage_priority(c.race, c.items, c.full_plate, c.weapons)
            },
            |_, score| scores.push(score),
        )?;
        Ok(scores)
    }
}

#[cfg(test)]
mod enrage_tests {
    use super::*;
    use crate::{
        armor::Armor,
        fury::rotation::{hybrid::Candidate, Grid},
        markov::{self, Outcome},
    };

    const HAND: Weapon = Weapon {
        min: 300.,
        max: 420.,
        speed: 3.6,
        dps: 100.,
    };
    const BASE: EnrageCycle = EnrageCycle {
        gcd_us: [1_500_000, 1_304_000],
        bt_chance: 0.45,
        bt_crit: 0.25,
        extension_us: [1_000_000, 2_000_000],
        bt_duration_us: 4_000_000,
        rampage_duration_us: 4_000_000,
        white_rage: [3.24, 4.6],
        bt_rage: 8.,
        rb_rage: 12.,
        net_cost: 75.,
    };

    fn close(a: f64, b: f64) {
        assert!((a - b).abs() <= 1e-9, "{a} != {b}");
    }

    // Independent closed form for a common duration and fixed clock, without
    // extensions. The last successful trigger gives the entire remaining time.
    fn closed(gcd: u64, duration: u64, blood: f64, q: f64) -> EnrageExposure {
        let mut result = EnrageExposure::default();
        for phase in 0..3 {
            let at = |age: u64| [blood, q, q][(phase + 3 - age as usize % 3) % 3];
            let past = (duration - 1) / gcd;
            result.active[phase] = 1. - (1..=past).map(|k| 1. - at(k)).product::<f64>();
            let mut none = 1.;
            for k in 0..=past {
                result.seconds[1] += none * at(k) * (duration - k * gcd).min(gcd) as f64 * 1e-6;
                none *= 1. - at(k);
            }
        }
        result.seconds[0] = 3e-6 * gcd as f64 - result.seconds[1];
        result
    }

    #[test]
    fn fixed_clock_matches_last_refresh_law_at_and_between_expiries() {
        for gcd in [750_000, 1_000_000, 1_257_000, 1_500_000] {
            for blood in [0., 0.3, 0.45, 1.] {
                for q in [0., 0.2, 0.5, 1., 1.5] {
                    let cycle = EnrageCycle {
                        gcd_us: [gcd; 2],
                        bt_chance: blood,
                        extension_us: [0; 2],
                        white_rage: [0.; 2],
                        rb_rage: 0.,
                        bt_rage: 2. * q * BASE.net_cost,
                        ..BASE
                    };
                    let (result, spent) = cycle.solve().unwrap();
                    close(spent, q.min(1.));
                    let expected = closed(gcd, cycle.bt_duration_us, blood, q.min(1.));
                    for i in 0..3 {
                        close(result.active[i], expected.active[i]);
                    }
                    for i in 0..2 {
                        close(result.seconds[i], expected.seconds[i]);
                    }
                }
            }
        }
    }

    #[test]
    fn coupled_solution_matches_full_stationary_equations_and_resource_balance() {
        // Rebuild the joint law independently on (phase, timer), allowing
        // different durations to catch an exchange of the two refreshes.
        for gcd_us in [
            [1_500_000, 1_304_000],
            [1_150_000, 1_150_000],
            [1_080_000, 939_000],
        ] {
            for extension_us in [[0, 0], [500_000, 1_000_000], [1_000_000, 2_000_000]] {
                for bt_crit in [0., 0.37, 1.] {
                    let model = EnrageCycle {
                        gcd_us,
                        extension_us,
                        bt_crit,
                        rampage_duration_us: 3_900_000,
                        ..BASE
                    };
                    let (result, q) = model.solve().unwrap();
                    assert!(0. < q && q < 1.);
                    let oracle = markov::stationary((0usize, 0u64), |(phase, t)| {
                        let gcd = gcd_us[usize::from(t != 0)];
                        let seconds = gcd as f64 / 1e6;
                        let edge = |duration: u64, probability: f64, rage: f64| {
                            let up = duration.min(gcd) as f64 / 1e6;
                            Outcome {
                                next: ((phase + 1) % 3, duration.saturating_sub(gcd)),
                                probability,
                                seconds,
                                rewards: [
                                    up,
                                    rage + up * model.white_rage[1]
                                        + (seconds - up) * model.white_rage[0],
                                ],
                            }
                        };
                        if phase != 0 {
                            return vec![
                                edge(t, 1. - q, model.rb_rage),
                                edge(model.rampage_duration_us, q, -model.net_cost),
                            ];
                        }
                        let mut row = vec![];
                        for (start, p) in [
                            (t, 1. - model.bt_chance),
                            (model.bt_duration_us, model.bt_chance),
                        ] {
                            if start == 0 {
                                row.push(edge(0, p, model.bt_rage));
                            } else {
                                row.push(edge(
                                    start + extension_us[0],
                                    p * (1. - bt_crit),
                                    model.bt_rage,
                                ));
                                row.push(edge(start + extension_us[1], p * bt_crit, model.bt_rage));
                            }
                        }
                        row
                    })
                    .unwrap();
                    for i in 0..3 {
                        let active: f64 = oracle
                            .probabilities
                            .iter()
                            .filter(|&(&(phase, timer), _)| phase == i && timer > 0)
                            .map(|(_, p)| *p)
                            .sum();
                        close(result.active[i], 3. * active);
                    }
                    close(result.seconds.iter().sum(), 3. * oracle.mean_seconds);
                    close(
                        result.seconds[1],
                        3. * oracle.mean_seconds * oracle.rates[0],
                    );
                    close(oracle.rates[1], 0.);
                }
            }
        }
    }

    #[test]
    fn uncontrolled_extension_is_rejected() {
        let unbounded = EnrageCycle {
            extension_us: [1_000_000, 3 * BASE.gcd_us[1]],
            ..BASE
        };
        assert!(matches!(unbounded.solve(), Err(Failure::UnsupportedHaste)));
    }

    #[test]
    fn score_reconstructs_both_hands_and_yellow_damage_from_the_closed_form() {
        // No Focus in Chaos or Frenzied Enrage. Both white rage rates agree,
        // so the marginal spend fraction can be computed without iteration.
        let f = Fury::new(&[
            (112261, 1),
            (112265, 1),
            (112277, 1),
            (112268, 1),
            (119112, 1),
            (112216, 1),
            (117400, 1),
            (118834, 1),
        ])
        .unwrap();
        let race = "blood_elf";
        let weapons = [&HAND; 2];
        let dps = [HAND.dps; 2];
        for haste in [0., 50., 180., 350.] {
            let items = [ItemStats {
                strength: 205.,
                ratings: [120., haste, 160., 50.],
                ..Default::default()
            }];
            let (stats, raw) = f.precombat_with_berserk(race, &items, true, 0).unwrap();
            let strikes = f.strike_terms(race, &stats, dps).unwrap();
            let crit = f.racial_critical(race).unwrap();
            let gcd = strikes.hasted_gcd_ms * 1000;
            let seconds = gcd as f64 * 3e-6;
            let autos = [false, true].map(|enraged| {
                f.auto_attacks(
                    race,
                    &stats,
                    weapons,
                    Active {
                        enraged,
                        ..Default::default()
                    },
                )
                .unwrap()
            });
            let rage = f.rage_rules(false).unwrap();
            let rampage = f
                .rampage(
                    &stats,
                    dps,
                    crit,
                    RampageState {
                        strength_before_floor: Some(raw),
                        ..Default::default()
                    },
                )
                .unwrap();
            let cost = rampage
                .outcomes()
                .iter()
                .map(|o| o.probability * (rampage.cost - o.refund))
                .sum();
            let [b, r, p] = rates(
                3. / seconds,
                autos[0].rage_per_second(),
                rage.strike(Strike::Bloodthirst).unwrap().points(),
                rage.strike(Strike::RagingBlow).unwrap().points(),
                cost,
            );
            let law = closed(gcd, strikes.duration_us, strikes.enrage, p / (p + r));
            let rb_up = (law.active[1] + law.active[2]) / 2.;
            let mut score = p * rampage.damage.iter().sum::<f64>();
            for i in 0..2 {
                let thorim = f
                    .lightning_strikes(
                        &stats,
                        dps,
                        crit,
                        ThunderState {
                            enraged: i == 1,
                            ..Default::default()
                        },
                    )
                    .unwrap()
                    .raging_blow_multiplier;
                score += autos[i].dps() * law.seconds[i] / seconds;
                score += b
                    * [1. - law.active[0], law.active[0]][i]
                    * strikes.bt_hit[i]
                    * (1. - strikes.bt_crit + strikes.bt_crit * strikes.bt_critical_factor);
                score += r * [1. - rb_up, rb_up][i] * strikes.rb_mean[i] * thorim;
            }
            close(
                f.enrage_priority(race, &items, true, weapons).unwrap(),
                score,
            );
        }
    }

    #[test]
    fn both_enrage_talents_keep_candidate_order_across_worker_counts() {
        for talent in [112267, 119112] {
            let f = Fury::new(&[
                (112261, 1),
                (112265, 1),
                (112277, 1),
                (112268, 1),
                (112272, 1),
                (112292, 2),
                (talent, 1),
            ])
            .unwrap();
            let items = (0..32)
                .map(|i| {
                    [ItemStats {
                        strength: 200. + i as f64,
                        ratings: [100., 10. * i as f64, 150., 50.],
                        ..Default::default()
                    }]
                })
                .collect::<Vec<_>>();
            let candidates = items
                .iter()
                .map(|items| Candidate {
                    build: &f,
                    race: "blood_elf",
                    items,
                    full_plate: true,
                    weapons: [&HAND; 2],
                    target: Armor::RAID_90.into(),
                    resolution: Grid::Exact.into(),
                })
                .collect::<Vec<_>>();
            let scalar = items
                .iter()
                .map(|items| {
                    f.enrage_priority("blood_elf", items, true, [&HAND; 2])
                        .unwrap()
                })
                .collect::<Vec<_>>();
            assert_eq!(
                Candidate::enrage_priorities(&candidates, 1).unwrap(),
                scalar
            );
            assert_eq!(
                Candidate::enrage_priorities(&candidates, 8).unwrap(),
                scalar
            );
            assert!(Candidate::enrage_priorities(&candidates, 0).is_err());
            assert!(f
                .enrage_priority("blood_elf", &[], true, [&HAND, &Weapon { dps: 0., ..HAND }])
                .is_err());
        }
        assert!(Fury::new(&[])
            .unwrap()
            .enrage_priority("blood_elf", &[], true, [&HAND; 2])
            .is_err());
    }
}
