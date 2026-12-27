//! Analytic marginalization of both weapon phases over a decision interval.
//! Each hand's phase is uniform. Equal periods are synchronized. Different
//! periods are treated as independent. One bin drops serial correlation.
//! More bins retain the joint law of resource and synchronized hand phase.
//! No swing trajectory is generated.
use super::{
    auto_attacks::{AutoAttacks, Hand, ResultKind},
    rage::Rage,
};
use crate::Error;
use std::collections::BTreeMap;

#[derive(Clone, Copy)]
struct Weapon {
    period: f64,
    hit: [f64; 2],
    gain: f64,
}

impl Weapon {
    fn new(normal: Hand, active: Hand) -> Result<Self, Error> {
        if normal.interval_seconds != active.interval_seconds {
            return Err(Error::Stats);
        }
        let gain = normal.outcomes[1].rage;
        if [normal, active]
            .iter()
            .flat_map(|h| h.outcomes)
            .filter(|o| o.kind != ResultKind::Miss)
            .any(|o| o.rage != gain)
        {
            return Err(Error::Stats);
        }
        Ok(Self {
            period: normal.interval_seconds,
            gain,
            hit: [normal, active].map(|hand| {
                hand.outcomes
                    .iter()
                    .filter(|o| o.kind != ResultKind::Miss)
                    .map(|o| o.probability)
                    .sum()
            }),
        })
    }
    fn chance(&self, normal: f64, active: f64) -> f64 {
        (self.hit[0] * normal + self.hit[1] * active) / self.period
    }

    /// For uniform phase u in [0,1), a window of x periods includes
    /// floor(x) + [u < fract(x)] swings. The whole window and its active
    /// prefix share u, so their two cut points yield at most three cases.
    fn phases(&self, seconds: f64, enraged: f64) -> impl Iterator<Item = (f64, usize, usize)> {
        let total = seconds / self.period;
        let active = enraged / self.period;
        let (a, b) = (total.fract(), active.fract());
        let (lo, hi) = (a.min(b), a.max(b));
        [(0., lo), (lo, hi), (hi, 1.)]
            .into_iter()
            .filter(|(left, right)| left < right)
            .map(move |(left, right)| {
                let n = total as usize + usize::from(left < a);
                let k = active as usize + usize::from(left < b);
                (right - left, n - k, k)
            })
    }

    /// Coefficients of the product of the two binomial generating
    /// polynomials, conditional on the counts before and after Enrage ends.
    fn hits(&self, plain: usize, active: usize) -> Vec<f64> {
        if self.gain == 0. {
            return vec![1.];
        }
        let mut law = vec![1.];
        for (n, p) in [(plain, self.hit[0]), (active, self.hit[1])] {
            for _ in 0..n {
                law.push(0.);
                for k in (1..law.len()).rev() {
                    law[k] = (1. - p) * law[k] + p * law[k - 1];
                }
                law[0] *= 1. - p;
            }
        }
        law
    }

    fn marginal(&self, seconds: f64, enraged: f64) -> Vec<f64> {
        let mut law = Vec::new();
        for (w, plain, active) in self.phases(seconds, enraged) {
            let hits = self.hits(plain, active);
            law.resize(law.len().max(hits.len()), 0.);
            for (p, conditional) in law.iter_mut().zip(hits) {
                *p += w * conditional;
            }
        }
        law
    }
}

pub(super) struct WeaponWindow {
    hands: [Weapon; 2],
    damage_rate: [f64; 2],
    gains: [Rage; 4],
}

impl WeaponWindow {
    pub(super) fn new(normal: AutoAttacks, active: AutoAttacks) -> Result<Self, Error> {
        let main = Weapon::new(normal.main, active.main)?;
        let off = Weapon::new(normal.off, active.off)?;
        Ok(Self {
            hands: [main, off],
            damage_rate: [normal.dps(), active.dps()],
            gains: [
                Rage::default(),
                Rage::from_points(main.gain)?,
                Rage::from_points(off.gain)?,
                Rage::from_points(main.gain + off.gain)?,
            ],
        })
    }

    /// Use the allocation-free four-outcome law whenever neither hand
    /// can swing twice. Longer gaps use a mixture over the phase ranges.
    pub(super) fn terms(
        &self,
        seconds: f64,
        enraged: f64,
    ) -> Result<(f64, impl Iterator<Item = (Rage, f64)>), Error> {
        if !seconds.is_finite() || seconds <= 0. || !(0. ..=seconds).contains(&enraged) {
            return Err(Error::Stats);
        }
        let plain = seconds - enraged;
        let damage = self.damage_rate[0] * plain + self.damage_rate[1] * enraged;
        let (short, long) = if self.hands.iter().all(|h| seconds <= h.period) {
            (Some(self.single(seconds, enraged)), Vec::new())
        } else {
            (None, self.multiple(seconds, enraged)?)
        };
        Ok((damage, short.into_iter().flatten().chain(long)))
    }

    /// Integrate over a uniform phase *within the current bin*. A window
    /// spans x = seconds/period * bins bin widths. Translation of a unit
    /// phase bin by x overlaps at most two successor bins. An Enrage
    /// boundary can split one of these intervals again. All lengths are
    /// calculated in integer microseconds to avoid spurious tiny edges.
    pub(super) fn joint(
        &self,
        micros: u64,
        enraged: u64,
        phase: u8,
        bins: u8,
    ) -> Result<(f64, impl Iterator<Item = (Rage, f64, u8)>), Error> {
        if phase >= bins || micros == 0 || enraged > micros {
            return Err(Error::Stats);
        }
        let mut marginal = None;
        let mut joint = Vec::new();
        let mut damage = 0.;
        if bins == 1 {
            let (mean, law) = self.terms(micros as f64 / 1e6, enraged as f64 / 1e6)?;
            marginal = Some(law);
            damage = mean;
        } else {
            let [main, off] = self.hands;
            if main.period != off.period {
                return Err(Error::Stats);
            }
            let period = (main.period * 1e6).round() as u64;
            let bins = u64::from(bins);
            let phase = u64::from(phase);
            let shift = micros.checked_mul(bins).ok_or(Error::Overflow)?;
            let prefix = enraged * bins;
            if period == 0 || period > u64::MAX / bins {
                return Err(Error::Stats);
            }
            let mut cuts = [0, period - shift % period, period - prefix % period, period];
            cuts.sort_unstable();
            for pair in cuts.windows(2) {
                let (l, r) = (pair[0], pair[1]);
                if l == r {
                    continue;
                }
                let position = |x: u64| phase + x / period + u64::from(l >= period - x % period);
                let next = position(shift);
                let active = position(prefix) / bins;
                let plain = next / bins - active;
                let p = (r - l) as f64 / period as f64;
                let destination = (next % bins) as u8;
                damage += p
                    * main.period
                    * (plain as f64 * self.damage_rate[0] + active as f64 * self.damage_rate[1]);
                match plain + active {
                    0 => joint.push((Rage::default(), p, destination)),
                    1 => {
                        for (gain, w) in self.single(main.period, active as f64 * main.period) {
                            if w > 0. {
                                joint.push((gain, p * w, destination));
                            }
                        }
                    }
                    n => {
                        Rage::from_points(n as f64 * (main.gain + off.gain))?;
                        let (a, b) = (
                            main.hits(plain as usize, active as usize),
                            off.hits(plain as usize, active as usize),
                        );
                        for (i, &m) in a.iter().enumerate() {
                            for (j, &o) in b.iter().enumerate() {
                                if m * o > 0. {
                                    let gain = Rage::from_points(
                                        i as f64 * main.gain + j as f64 * off.gain,
                                    )?;
                                    joint.push((gain, p * m * o, destination));
                                }
                            }
                        }
                    }
                }
            }
        }
        Ok((
            damage,
            marginal
                .into_iter()
                .flatten()
                .map(|(r, p)| (r, p, 0))
                .chain(joint),
        ))
    }

    fn single(&self, seconds: f64, enraged: f64) -> [(Rage, f64); 4] {
        let plain = seconds - enraged;
        let [m, o] = self.hands.map(|h| h.chance(plain, enraged));
        let [main, off] = self.hands;
        let p = if main.period == off.period {
            let pair = |k: usize| {
                let (a, b) = (main.hit[k], off.hit[k]);
                [(1. - a) * (1. - b), a * (1. - b), (1. - a) * b, a * b]
            };
            let (n, e) = (pair(0), pair(1));
            let mut p = std::array::from_fn(|i| (plain * n[i] + enraged * e[i]) / main.period);
            p[0] += 1. - seconds / main.period;
            p
        } else {
            [(1. - m) * (1. - o), m * (1. - o), (1. - m) * o, m * o]
        };
        std::array::from_fn(|i| (self.gains[i], p[i]))
    }

    fn multiple(&self, seconds: f64, enraged: f64) -> Result<Vec<(Rage, f64)>, Error> {
        let [main, off] = self.hands;
        let maximum = self.hands.map(|h| h.gain * (seconds / h.period).ceil());
        Rage::from_points(maximum[0] + maximum[1])?;
        let mut law = BTreeMap::new();
        let mut combine = |weight: f64, m: &[f64], o: &[f64]| -> Result<(), Error> {
            for (i, &a) in m.iter().enumerate() {
                for (j, &b) in o.iter().enumerate() {
                    if a * b > 0. {
                        let gain = Rage::from_points(i as f64 * main.gain + j as f64 * off.gain)?;
                        *law.entry(gain).or_insert(0.) += weight * a * b;
                    }
                }
            }
            Ok(())
        };
        if main.period == off.period {
            for (w, n, k) in main.phases(seconds, enraged) {
                combine(w, &main.hits(n, k), &off.hits(n, k))?;
            }
        } else {
            combine(
                1.,
                &main.marginal(seconds, enraged),
                &off.marginal(seconds, enraged),
            )?;
        }
        Ok(law.into_iter().collect())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        fury::{auto_attacks::Active, Fury},
        stock::Weapon as Gear,
    };
    #[test]
    fn separate_periods_and_partial_miss_suppression() {
        let f = Fury::new(&[(112272, 1)]).unwrap();
        let stats = f.precombat("dwarf", &[], false).unwrap();
        let a = Gear {
            min: 250.,
            max: 400.,
            speed: 3.6,
            dps: 90.,
        };
        let b = Gear { speed: 2.6, ..a };
        let hands = |enraged| {
            f.auto_attacks(
                "dwarf",
                &stats,
                [&a, &b],
                Active {
                    enraged,
                    ..Default::default()
                },
            )
            .unwrap()
        };
        let w = WeaponWindow::new(hands(false), hands(true)).unwrap();
        let (damage, law) = w.terms(1.5, 0.5).unwrap();
        let law: Vec<_> = law.collect();
        let expected = hands(false).rage_per_second() + 0.5 * hands(true).rage_per_second();
        let gain = law.iter().map(|(r, p)| r.points() * p).sum::<f64>();
        assert!((gain - expected).abs() < 1e-12);
        assert!((damage - hands(false).dps() - 0.5 * hands(true).dps()).abs() < 1e-10);
        assert!((law[3].1 - (0.81 + 0.5) * (0.81 + 0.5) / (3.6 * 2.6)).abs() < 1e-12);
        let (damage, law) = w.terms(3., 1.).unwrap();
        let law: Vec<_> = law.collect();
        let gain = law.iter().map(|(r, p)| r.points() * p).sum::<f64>();
        assert!((gain - 2. * expected).abs() < 1e-12);
        assert!((damage - 2. * hands(false).dps() - hands(true).dps()).abs() < 1e-10);
        // The extra off-hand attempt requires a phase in the first 0.4 s.
        // Its first swing then cannot miss. Main-hand phase is independent.
        let both = (1. + 2. * 0.81) / 3.6 * (0.4 / 2.6) * 0.81;
        assert!((law.last().unwrap().1 - both).abs() < 1e-12);
        let synced = |enraged| {
            f.auto_attacks(
                "dwarf",
                &stats,
                [&a, &a],
                Active {
                    enraged,
                    ..Default::default()
                },
            )
            .unwrap()
        };
        let same = WeaponWindow::new(synced(false), synced(true)).unwrap();
        let (_, law) = same.terms(1.5, 0.5).unwrap();
        let law: Vec<_> = law.collect();
        assert!((law[3].1 - (0.81 * 0.81 + 0.5) / 3.6).abs() < 1e-12);
    }

    #[test]
    fn synchronized_phases_share_counts_across_the_enrage_cut() {
        let hand = |gain| Weapon {
            period: 2.,
            hit: [0.5, 1.],
            gain,
        };
        let w = WeaponWindow {
            hands: [hand(10.), hand(1.)],
            damage_rate: [1., 2.],
            gains: [0., 10., 1., 11.].map(|r| Rage::from_points(r).unwrap()),
        };
        let probabilities = |seconds, active| {
            let (_, law) = w.terms(seconds, active).unwrap();
            let mut p = [0.; 34];
            for (rage, weight) in law {
                p[rage.points() as usize] += weight;
            }
            assert_eq!(p.iter().sum::<f64>(), 1.);
            p
        };
        // One quarter has an active pair and a plain pair, another
        // quarter two plain pairs, the other half one plain pair.
        let p = probabilities(3., 0.5);
        assert_eq!((p[22], p[20], p[0]), (5. / 64., 1. / 64., 9. / 64.));
        // The cut points can also be in the opposite order.
        let p = probabilities(3., 1.5);
        assert_eq!((p[22], p[20], p[0]), (1. / 8., 0., 1. / 16.));
        // Exact multiples of a period have no count ambiguity.
        let p = probabilities(6., 4.);
        assert_eq!([p[22], p[23], p[32], p[33]], [0.25; 4]);
        assert_eq!(probabilities(6., 6.)[33], 1.);
        assert_eq!(probabilities(6., 0.)[33], 1. / 64.);
    }

    #[test]
    fn thane_wait_between_generators_can_exceed_a_weapon_period() {
        use crate::{
            armor::Armor,
            fury::{priority::Branch, rotation::Grid},
        };

        let f = Fury::new(&[(112261, 1), (112265, 1), (112277, 1)]).unwrap();
        let a = Gear {
            min: 250.,
            max: 400.,
            speed: 3.6,
            dps: 90.,
        };
        let b = Gear { speed: 2.6, ..a };
        for weapons in [[&a, &b], [&b, &b]] {
            let rates = f
                .rotation(
                    Branch::Thane,
                    "dwarf",
                    &[],
                    false,
                    weapons,
                    Armor::RAID_90,
                    Grid::Five,
                )
                .unwrap();
            assert!(rates.idle_fraction > 0.);
            assert!(rates.residual < 1e-11);
            assert!((rates.generated - rates.spent - rates.wasted).abs() < 1e-9);
        }
    }
}

#[cfg(test)]
mod phase_tests {
    use super::*;
    fn synced() -> WeaponWindow {
        let w = Weapon {
            period: 3.6,
            hit: [0.81, 1.],
            gain: 4.,
        };
        WeaponWindow {
            hands: [w, Weapon { gain: 2., ..w }],
            damage_rate: [10., 15.],
            gains: [0., 4., 2., 6.].map(|r| Rage::from_points(r).unwrap()),
        }
    }

    #[test]
    fn integrating_all_bins_recovers_the_uniform_phase_law() {
        let w = synced();
        for (micros, active) in [
            (1_500_000, 0),
            (1_234_567, 654_321),
            (3_600_000, 3_600_000),
            (9_200_000, 4_000_000),
        ] {
            let (mean, law) = w.terms(micros as f64 / 1e6, active as f64 / 1e6).unwrap();
            let mut baseline = BTreeMap::<_, f64>::new();
            for (r, p) in law {
                *baseline.entry(r).or_default() += p;
            }
            for n in [1, 2, 7, 12, 24] {
                let mut next = vec![0.; n as usize];
                let mut diff = baseline.clone();
                let mut damage = 0.;
                for i in 0..n {
                    let (value, law) = w.joint(micros, active, i, n).unwrap();
                    damage += value / f64::from(n);
                    for (r, p, j) in law {
                        *diff.entry(r).or_default() -= p / f64::from(n);
                        next[j as usize] += p;
                    }
                }
                assert!(diff.values().all(|p| p.abs() < 1e-12));
                assert!(next.iter().all(|p| (p - 1.).abs() < 1e-12));
                assert!((damage - mean).abs() < 1e-10);
            }
        }
    }

    #[test]
    fn synchronized_swings_move_mass_to_the_correct_bin() {
        let w = synced();
        let law = |i| {
            w.joint(1_500_000, 1_500_000, i, 12)
                .unwrap()
                .1
                .collect::<Vec<_>>()
        };
        assert_eq!(law(0), vec![(Rage::default(), 1., 5)]);
        assert_eq!(law(6), vec![(Rage::default(), 1., 11)]);
        assert_eq!(law(7), vec![(Rage::from_points(6.).unwrap(), 1., 0)]);
        assert!(w.joint(1, 0, 12, 12).is_err());
        assert!(w.joint(1, 0, 0, 0).is_err());
    }
}
