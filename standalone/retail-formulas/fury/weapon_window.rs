//! Analytic marginalization of both weapon phases over a decision interval.
//! Each hand's phase is uniform. Equal periods are synchronized. Different
//! periods are treated as independent. One bin drops serial correlation.
//! More bins retain the joint law of resource and synchronized hand phase.
//! No swing trajectory is generated.
mod fixed;
use super::{
    auto_attacks::{AutoAttacks, Hand, ResultKind},
    rage::Rage,
};
use crate::Error;
pub(super) use fixed::{Arrivals, Schedule};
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

// Store only the probabilities. The gains and their order are identical
// for all one-pair cases, including zero-probability misses.
#[derive(Default)]
struct ShortGcd {
    micros: u64,
    probabilities: [[f64; 4]; 2],
    damage: [f64; 2],
}

// One contiguous buffer holds all phase transitions. Each row is a slice
// in the exact order produced by the uncached integrator.
type Transition = (Rage, f64, u8);

#[derive(Default)]
struct BinnedGcd {
    micros: u64,
    rows: Vec<(f64, std::ops::Range<usize>)>,
    transitions: Vec<Transition>,
}

enum Joint<'a> {
    Pair(std::array::IntoIter<(Rage, f64), 4>),
    Multiple(std::vec::IntoIter<(Rage, f64)>),
    Binned(std::vec::IntoIter<Transition>),
    Cached(std::slice::Iter<'a, Transition>),
}

impl Iterator for Joint<'_> {
    type Item = Transition;

    #[inline]
    fn next(&mut self) -> Option<Self::Item> {
        let (gain, probability) = match self {
            Self::Pair(it) => it.next()?,
            Self::Multiple(it) => it.next()?,
            Self::Binned(it) => return it.next(),
            Self::Cached(it) => return it.next().copied(),
        };
        Some((gain, probability, 0))
    }
}

pub(super) struct WeaponWindow {
    hands: [Weapon; 2],
    damage_rate: [f64; 2],
    // Per hand and Enrage flag, including hit chance and crit.
    damage: [[f64; 2]; 2],
    gains: [Rage; 4],
    gcd: ShortGcd,
    binned: BinnedGcd,
}

impl WeaponWindow {
    pub(super) fn new(normal: AutoAttacks, active: AutoAttacks) -> Result<Self, Error> {
        let main = Weapon::new(normal.main, active.main)?;
        let off = Weapon::new(normal.off, active.off)?;
        Ok(Self {
            hands: [main, off],
            gcd: ShortGcd::default(),
            binned: BinnedGcd::default(),
            damage_rate: [normal.dps(), active.dps()],
            damage: [[normal.main, active.main], [normal.off, active.off]].map(|hand| {
                hand.map(|h| h.outcomes.iter().map(|o| o.probability * o.damage).sum())
            }),
            gains: [
                Rage::default(),
                Rage::from_points(main.gain)?,
                Rage::from_points(off.gain)?,
                Rage::from_points(main.gain + off.gain)?,
            ],
        })
    }

    /// One synchronized attempt per hand at time zero, before Enrage.
    /// Damage is before armor. Keep all four gains separate for the
    /// caller's cap and opening decision, then start the next period in
    /// phase zero. No extra uniform-phase wait precedes this pair.
    pub(super) fn opening_pair(&self) -> Result<(f64, [(Rage, f64); 4]), Error> {
        let [main, off] = self.hands;
        if main.period != off.period
            || !main.period.is_finite()
            || main.period <= 0.
            || !(0. ..=1.).contains(&main.hit[0])
            || !(0. ..=1.).contains(&off.hit[0])
            || self.damage_rate[0] < 0.
        {
            return Err(Error::Stats);
        }
        let damage = main.period * self.damage_rate[0];
        if !damage.is_finite() {
            return Err(Error::Overflow);
        }
        Ok((
            damage,
            self.pair(Self::pair_probabilities(main.hit[0], off.hit[0])),
        ))
    }

    /// Two frequent uniform-phase rows have no internal Enrage boundary.
    /// Resolve them once per stat window using exactly the ordinary law.
    pub(super) fn with_gcd(mut self, micros: u64) -> Self {
        let seconds = micros as f64 / 1e6;
        self.binned = BinnedGcd {
            micros,
            ..Default::default()
        };
        self.gcd =
            if self.hands[0].period == self.hands[1].period && seconds <= self.hands[0].period {
                let active = [0., seconds];
                ShortGcd {
                    micros,
                    probabilities: active.map(|up| self.single_probabilities(seconds, up)),
                    damage: active.map(|up| self.mean_damage(seconds, up)),
                }
            } else {
                ShortGcd::default()
            };
        self
    }

    /// Cache the two full-GCD laws at each synchronized hand phase.
    /// A partial Enrage window or another bin count still integrates
    /// the original interval. One bin uses the existing uniform law.
    pub(super) fn with_bins(mut self, bins: u8) -> Result<Self, Error> {
        let micros = self.binned.micros;
        if bins == 0 || micros == 0 {
            return Err(Error::Stats);
        }
        let mut table = BinnedGcd {
            micros,
            ..Default::default()
        };
        if bins > 1 {
            let count = 2 * usize::from(bins);
            table.rows.reserve_exact(count);
            table.transitions.reserve(4 * count);
            for phase in 0..bins {
                for active in [0, micros] {
                    let start = table.transitions.len();
                    let damage =
                        self.append_binned(micros, active, phase, bins, &mut table.transitions)?;
                    table.rows.push((damage, start..table.transitions.len()));
                }
            }
        }
        self.binned = table;
        Ok(self)
    }

    // Common support for the next pair of synchronized attacks, expressed
    // in units of 1/bins microseconds. The support has width one period
    // in those units. Its left endpoint carries no point mass.
    fn bin_support(&self, phase: u8, bins: u8) -> Result<(u64, u64), Error> {
        let period = self.hands[0].period;
        let ticks = (period * 1e6).round() as u64;
        if phase >= bins
            || self.hands[1].period != period
            || ticks == 0
            || ticks > u64::MAX / u64::from(bins)
        {
            return Err(Error::Stats);
        }
        Ok((ticks, u64::from(bins - 1 - phase) * ticks))
    }

    /// Can an attack land before this cut? Uniform hand phases always
    /// assign positive mass to a nonempty interval.
    pub(super) fn can_swing(&self, end: u64, phase: u8, bins: u8) -> Result<bool, Error> {
        if bins == 1 && phase == 0 {
            return Ok(end > 0);
        }
        let (_, start) = self.bin_support(phase, bins)?;
        Ok(end.checked_mul(u64::from(bins)).ok_or(Error::Overflow)? > start)
    }

    /// Expected damage of both hands on [from, to), in microseconds from
    /// the row origin. Every piece uses the original phase and unchanged
    /// periods, even if its damage rates come from a different stack count.
    pub(super) fn damage_between(
        &self,
        from: u64,
        to: u64,
        enraged: bool,
        phase: u8,
        bins: u8,
    ) -> Result<f64, Error> {
        if from > to || phase >= bins {
            return Err(Error::Stats);
        }
        let seconds = if bins == 1 {
            // Uniform phase for each hand, including independent periods.
            (to - from) as f64 / 1e6
        } else {
            let period = self.hands[0].period;
            let (ticks, start) = self.bin_support(phase, bins)?;
            let bins = u64::from(bins);
            to.checked_mul(bins).ok_or(Error::Overflow)?;
            // Each complete period contributes one pair. In the remainder
            // the next pair is uniform over the bin counted from the right:
            // in units of 1/bins microseconds its support has width ticks.
            // Keep both integrals in integers until subtraction. Their sum
            // of whole and partial terms fits since to,ticks <= MAX / bins.
            let integral = |t: u64| {
                let rem = t % ticks;
                t - rem + (rem * bins).saturating_sub(start).min(ticks)
            };
            (integral(to) - integral(from)) as f64 / ticks as f64 * period
        };
        let damage = seconds * self.damage_rate[usize::from(enraged)];
        if !damage.is_finite() {
            return Err(Error::Overflow);
        }
        Ok(damage)
    }

    fn mean_damage(&self, seconds: f64, enraged: f64) -> f64 {
        self.damage_rate[0] * (seconds - enraged) + self.damage_rate[1] * enraged
    }

    // Uncached uniform-phase reference, including sub-microsecond periods.
    #[cfg(test)]
    fn terms(
        &self,
        seconds: f64,
        enraged: f64,
    ) -> Result<(f64, impl Iterator<Item = (Rage, f64)>), Error> {
        if !seconds.is_finite() || seconds <= 0. || !(0. ..=seconds).contains(&enraged) {
            return Err(Error::Stats);
        }
        let damage = self.mean_damage(seconds, enraged);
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
    ) -> Result<(f64, impl Iterator<Item = Transition> + '_), Error> {
        if phase >= bins || micros == 0 || enraged > micros {
            return Err(Error::Stats);
        }
        if bins == 1 {
            if micros == self.gcd.micros && (enraged == 0 || enraged == micros) {
                let i = usize::from(enraged != 0);
                let law = self.pair(self.gcd.probabilities[i]);
                return Ok((self.gcd.damage[i], Joint::Pair(law.into_iter())));
            }
            let seconds = micros as f64 / 1e6;
            let active = enraged as f64 / 1e6;
            let damage = self.mean_damage(seconds, active);
            let law = if self.hands.iter().all(|h| seconds <= h.period) {
                Joint::Pair(self.single(seconds, active).into_iter())
            } else {
                Joint::Multiple(self.multiple(seconds, active)?.into_iter())
            };
            return Ok((damage, law));
        }
        if micros == self.binned.micros
            && (enraged == 0 || enraged == micros)
            && self.binned.rows.len() == 2 * usize::from(bins)
        {
            let index = 2 * usize::from(phase) + usize::from(enraged != 0);
            let (damage, range) = &self.binned.rows[index];
            return Ok((
                *damage,
                Joint::Cached(self.binned.transitions[range.clone()].iter()),
            ));
        }
        let mut joint = Vec::new();
        let damage = self.append_binned(micros, enraged, phase, bins, &mut joint)?;
        Ok((damage, Joint::Binned(joint.into_iter())))
    }

    fn append_binned(
        &self,
        micros: u64,
        enraged: u64,
        phase: u8,
        bins: u8,
        joint: &mut Vec<Transition>,
    ) -> Result<f64, Error> {
        let mut damage = 0.;
        {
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
        Ok(damage)
    }

    /// White attacks change rage generation under Recklessness and damage
    /// under Avatar. Check this separation once when preparing all four
    /// tables, including the Enrage-dependent hit chances of each hand.
    pub(super) fn independent_buffs(plain: &Self, avatar: &Self, reck: &Self, both: &Self) -> bool {
        [avatar, reck, both].iter().all(|other| {
            (0..2).all(|i| {
                plain.hands[i].period == other.hands[i].period
                    && plain.hands[i].hit == other.hands[i].hit
            })
        }) && plain.gains == avatar.gains
            && reck.gains == both.gains
            && plain.damage_rate == reck.damage_rate
            && avatar.damage_rate == both.damage_rate
    }

    /// The joint phase and rage law needs only the Recklessness boundary.
    /// If Avatar also expires, replace the suffix damage at the *original*
    /// hand phase. Its conditional expectation does not affect the successor.
    pub(super) fn split_buffs(
        &self,
        without_reck: &Self,
        without_avatar: &Self,
        micros: u64,
        enraged: u64,
        [reck, avatar]: [u64; 2],
        phase: u8,
        bins: u8,
    ) -> Result<(f64, Vec<(Rage, f64, u8)>), Error> {
        let (mut damage, law) = self.split(without_reck, micros, enraged, reck, phase, bins)?;
        if avatar < micros {
            let suffix = |w: &Self| -> Result<f64, Error> {
                let cut = avatar.max(enraged);
                Ok(w.damage_between(avatar, cut, true, phase, bins)?
                    + w.damage_between(cut, micros, false, phase, bins)?)
            };
            damage += suffix(without_avatar)? - suffix(self)?;
        }
        Ok((damage, law))
    }

    /// Integrate one synchronized pair of hands across a change in damage
    /// and rage at `change` microseconds. The Enrage prefix can end on
    /// either side. Both cuts use the *same* initial phase: multiplying
    /// two independent marginal laws could create an extra pair of swings.
    pub(super) fn split(
        &self,
        after: &Self,
        micros: u64,
        enraged: u64,
        change: u64,
        phase: u8,
        bins: u8,
    ) -> Result<(f64, Vec<(Rage, f64, u8)>), Error> {
        let period = self.hands[0].period;
        if phase >= bins
            || micros == 0
            || enraged > micros
            || change > micros
            || !period.is_finite()
            || period <= 0.
            || self
                .hands
                .iter()
                .chain(&after.hands)
                .any(|h| h.period != period)
        {
            return Err(Error::Stats);
        }
        let bins = u64::from(bins);
        let phase = u64::from(phase);
        let ticks = (period * 1e6).round() as u64;
        if ticks == 0 || ticks > u64::MAX / bins {
            return Err(Error::Stats);
        }
        micros.checked_mul(bins).ok_or(Error::Overflow)?;
        // As in joint(), bins > 1 use integer microsecond translations.
        // The one-bin marginal uses the unrounded period.
        let width = if bins == 1 { 1. } else { ticks as f64 };
        let boundary = |us: u64| {
            if bins == 1 {
                let turns = (us as f64 / 1e6) / period;
                (turns as u64, 1. - turns.fract())
            } else {
                let shift = us * bins;
                (shift / ticks, (ticks - shift % ticks) as f64)
            }
        };
        let [end, active, before] = [micros, enraged, change].map(boundary);
        end.0.checked_add(phase + 1).ok_or(Error::Overflow)?;
        let mut cuts = [0., end.1, active.1, before.1, width];
        cuts.sort_unstable_by(f64::total_cmp);
        let mut damage = 0.;
        let mut law = Vec::new();
        for pair in cuts.windows(2) {
            let (l, r) = (pair[0], pair[1]);
            if l == r {
                continue;
            }
            let position = |(shift, cut)| phase + shift + u64::from(l >= cut);
            let next = position(end);
            let destination = (next % bins) as u8;
            let weight = (r - l) / width;
            let total = next / bins;
            let prefix = position(before) / bins;
            let active = position(active) / bins;
            let counts = [
                (self, prefix.saturating_sub(active), prefix.min(active)),
                (
                    after,
                    total - active.max(prefix),
                    active.saturating_sub(prefix),
                ),
            ];
            for (window, plain, up) in counts {
                damage += weight
                    * period
                    * (plain as f64 * window.damage_rate[0] + up as f64 * window.damage_rate[1]);
            }
            match total {
                0 => law.push((Rage::default(), weight, destination)),
                1 => {
                    let window = if prefix == 1 { self } else { after };
                    for (gain, p) in window.single(period, active as f64 * period) {
                        if p > 0. {
                            law.push((gain, weight * p, destination));
                        }
                    }
                }
                _ => {
                    // Coefficients of the product of four hit polynomials
                    // (two hands × two gain rules), conditional on counts.
                    Rage::from_points(
                        prefix as f64 * self.gains[3].points()
                            + (total - prefix) as f64 * after.gains[3].points(),
                    )?;
                    let mut gains = BTreeMap::from([(Rage::default(), 1.)]);
                    for (window, plain, up) in counts {
                        if plain + up == 0 {
                            continue;
                        }
                        for hand in &window.hands {
                            let hits = hand.hits(plain as usize, up as usize);
                            let mut product = BTreeMap::new();
                            for (i, p) in hits.into_iter().enumerate().filter(|(_, p)| *p > 0.) {
                                for (&gain, q) in &gains {
                                    let sum =
                                        Rage::from_points(gain.points() + i as f64 * hand.gain)?;
                                    *product.entry(sum).or_insert(0.) += p * q;
                                }
                            }
                            gains = product;
                        }
                    }
                    law.extend(
                        gains
                            .into_iter()
                            .map(|(gain, p)| (gain, p * weight, destination)),
                    );
                }
            }
        }
        Ok((damage, law))
    }

    fn single(&self, seconds: f64, enraged: f64) -> [(Rage, f64); 4] {
        self.pair(self.single_probabilities(seconds, enraged))
    }

    fn pair(&self, p: [f64; 4]) -> [(Rage, f64); 4] {
        std::array::from_fn(|i| (self.gains[i], p[i]))
    }

    fn pair_probabilities(m: f64, o: f64) -> [f64; 4] {
        [(1. - m) * (1. - o), m * (1. - o), (1. - m) * o, m * o]
    }

    fn single_probabilities(&self, seconds: f64, enraged: f64) -> [f64; 4] {
        let plain = seconds - enraged;
        let [main, off] = self.hands;
        if main.period == off.period {
            let pair = |k: usize| Self::pair_probabilities(main.hit[k], off.hit[k]);
            let (n, e) = (pair(0), pair(1));
            let mut p = std::array::from_fn(|i| (plain * n[i] + enraged * e[i]) / main.period);
            p[0] += 1. - seconds / main.period;
            p
        } else {
            let [m, o] = self.hands.map(|h| h.chance(plain, enraged));
            Self::pair_probabilities(m, o)
        }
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
    fn opening_pair_agrees_with_the_nine_outcomes_before_enrage() {
        let f = Fury::at_level(&[(112272, 1)], 81).unwrap();
        let mut stats = f.precombat("blood_elf", &[], false).unwrap();
        stats.crit = 0.4;
        stats.attack_haste = 0.8;
        let main = Gear {
            min: 54.,
            max: 102.,
            speed: 3.6,
            dps: 21.8,
        };
        let off = Gear {
            min: 52.,
            max: 87.,
            speed: 3.6,
            dps: 19.3,
        };
        let hands = |enraged| {
            f.auto_attacks(
                "blood_elf",
                &stats,
                [&main, &off],
                Active {
                    enraged,
                    ..Default::default()
                },
            )
            .unwrap()
        };
        let normal = hands(false);
        let mut expected = [0.; 4];
        let mut damage = 0.;
        let w = WeaponWindow::new(normal, hands(true))
            .unwrap()
            .with_gcd(1_200_000)
            .with_bins(24)
            .unwrap();
        let (reward, law) = w.opening_pair().unwrap();
        for pair in normal.joint() {
            let i = usize::from(pair.main != ResultKind::Miss)
                + 2 * usize::from(pair.off != ResultKind::Miss);
            assert_eq!(law[i].0, Rage::from_points(pair.rage).unwrap());
            expected[i] += pair.probability;
            damage += pair.probability * pair.damage;
        }
        assert!((reward - damage).abs() < 1e-10);
        for ((_, p), q) in law.into_iter().zip(expected) {
            assert!(q > 0. && (p - q).abs() < 1e-12);
        }
        // The following GCD in bin zero cannot pay the opener twice.
        let (next, mut rows) = w.joint(1_200_000, 0, 0, 24).unwrap();
        assert_eq!(next, 0.);
        assert!(rows.all(|(gain, _, _)| gain == Rage::default()));
    }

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
        assert_eq!(w.opening_pair(), Err(Error::Stats));
        let (damage, law) = w.terms(1.5, 0.5).unwrap();
        let pieces = w.damage_between(0, 500_000, true, 0, 1).unwrap()
            + w.damage_between(500_000, 1_500_000, false, 0, 1).unwrap();
        assert!((pieces - damage).abs() < 1e-10);
        assert_eq!(w.damage_between(0, 1, true, 0, 2), Err(Error::Stats));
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
            gcd: ShortGcd::default(),
            binned: BinnedGcd::default(),
            hands: [hand(10.), hand(1.)],
            damage_rate: [1., 2.],
            damage: [[1., 2.]; 2],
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

    const WINDOWS: [(u64, u64, u64); 6] = [
        (1_500_000, 0, 0),
        (1_500_000, 1_500_000, 1_500_000),
        (1_234_567, 654_321, 987_654),
        (3_600_000, 1_200_000, 1_200_000),
        (9_200_000, 4_000_000, 2_500_000),
        (9_200_000, 4_000_000, 6_000_000),
    ];

    pub(super) fn synced() -> WeaponWindow {
        let w = Weapon {
            period: 3.6,
            hit: [0.81, 1.],
            gain: 4.,
        };
        WeaponWindow {
            gcd: ShortGcd::default(),
            binned: BinnedGcd::default(),
            hands: [w, Weapon { gain: 2., ..w }],
            damage_rate: [10., 15.],
            damage: [[24., 36.], [12., 18.]],
            gains: [0., 4., 2., 6.].map(|r| Rage::from_points(r).unwrap()),
        }
    }

    #[test]
    fn opening_pair_validates_periods_hit_probabilities_and_damage() {
        for period in [0., f64::INFINITY, -1.] {
            let mut w = synced();
            for h in &mut w.hands {
                h.period = period;
            }
            assert_eq!(w.opening_pair(), Err(Error::Stats));
        }
        let mut w = synced();
        w.hands[0].hit[0] = f64::NAN;
        assert_eq!(w.opening_pair(), Err(Error::Stats));
        w.hands[0].hit[0] = 1.;
        w.hands[1].hit[0] = 0.;
        let (damage, law) = w.opening_pair().unwrap();
        assert_eq!(damage, 36.);
        assert_eq!(
            law.map(|(r, p)| (r.points(), p)),
            [(0., 0.), (4., 1.), (2., 0.), (6., 0.)]
        );
        w.damage_rate[0] = f64::MAX;
        assert_eq!(w.opening_pair(), Err(Error::Overflow));
    }

    #[test]
    fn prepared_gcd_preserves_damage_probability_bits_and_hand_order() {
        fn same(w: &WeaponWindow, micros: u64, active: u64) {
            let (expected, law) = w.terms(micros as f64 / 1e6, active as f64 / 1e6).unwrap();
            let (actual, joint) = w.joint(micros, active, 0, 1).unwrap();
            assert_eq!(actual.to_bits(), expected.to_bits());
            assert!(joint
                .map(|(r, p, phase)| (r, p.to_bits(), phase))
                .eq(law.map(|(r, p)| (r, p.to_bits(), 0))));
        }
        for gcd in [1_184_919, 1_222_222, 3_600_000] {
            let w = synced().with_gcd(gcd);
            assert_eq!(w.gcd.micros, gcd);
            for active in [0, 1, gcd / 2, gcd - 1, gcd] {
                same(&w, gcd, active);
            }
            same(&w, 2 * gcd, 0);
            same(&w, gcd / 3, gcd / 3);
            assert!(w.joint(gcd, gcd + 1, 0, 1).is_err());
            assert!(w.joint(gcd, 0, 1, 1).is_err());
            for phase in 0..2 {
                let a = synced();
                let (d, law) = a.joint(gcd, gcd, phase, 2).unwrap();
                let (actual, binned) = w.joint(gcd, gcd, phase, 2).unwrap();
                assert_eq!(d.to_bits(), actual.to_bits());
                assert!(law.eq(binned));
            }
        }

        let mut uneven = synced();
        uneven.hands[1].period = 2.6;
        let uneven = uneven.with_gcd(1_500_000);
        assert_eq!(uneven.gcd.micros, 0);
        same(&uneven, 1_500_000, 1_500_000);
        let long = synced().with_gcd(3_600_001);
        assert_eq!(long.gcd.micros, 0);
        same(&long, 3_600_001, 0);
    }

    #[test]
    fn cached_bin_rows_preserve_damage_bits_and_order_for_every_phase() {
        let law = |w: &WeaponWindow, micros, active, phase, bins| {
            let (damage, law) = w.joint(micros, active, phase, bins).unwrap();
            (
                damage.to_bits(),
                law.map(|(rage, p, next)| (rage, p.to_bits(), next))
                    .collect::<Vec<_>>(),
            )
        };
        for gcd in [1_184_919, 1_500_000, 3_600_000, 3_600_001, 9_200_000] {
            let raw = synced().with_gcd(gcd);
            for bins in [2, 3, 7, 24, 48, 255] {
                let cached = synced().with_gcd(gcd).with_bins(bins).unwrap();
                assert_eq!(cached.binned.rows.len(), 2 * usize::from(bins));
                for phase in 0..bins {
                    for (dt, active) in [
                        (gcd, 0),
                        (gcd, gcd),
                        (gcd, gcd / 2),
                        (gcd - 1, 0),
                        (gcd + 1, gcd + 1),
                    ] {
                        assert_eq!(
                            law(&raw, dt, active, phase, bins),
                            law(&cached, dt, active, phase, bins)
                        );
                    }
                }
                // Cache keys include resolution as well as time.
                for other in [1, 5] {
                    assert_eq!(
                        law(&raw, gcd, gcd, 0, other),
                        law(&cached, gcd, gcd, 0, other)
                    );
                }
                assert!(cached.joint(gcd, 0, bins, bins).is_err());
                assert!(cached.joint(0, 0, 0, bins).is_err());
                assert!(cached.joint(gcd, gcd + 1, 0, bins).is_err());
                assert!(cached.with_gcd(gcd + 1).binned.rows.is_empty());
            }
        }
    }

    #[test]
    fn preparing_a_binned_gcd_preserves_errors_and_one_bin_fallback() {
        let dt = 1_500_000;
        assert!(synced().with_gcd(dt).with_bins(0).is_err());
        assert!(synced().with_gcd(0).with_bins(2).is_err());
        assert!(matches!(
            synced().with_gcd(u64::MAX).with_bins(2),
            Err(Error::Overflow)
        ));
        let uneven = || {
            let mut w = synced();
            w.hands[1].period = 2.6;
            w.with_gcd(dt)
        };
        assert!(matches!(uneven().with_bins(2), Err(Error::Stats)));
        let single = uneven().with_bins(1).unwrap();
        assert!(single.binned.rows.is_empty());
        assert!(single.joint(dt, dt, 0, 1).is_ok());
        assert!(single.joint(dt, dt, 0, 2).is_err());
    }

    #[test]
    fn precomputed_hands_never_mask_a_change_inside_the_gcd() {
        let gcd = 1_234_567;
        let before = synced();
        let mut after = synced();
        after.damage_rate = [8., 12.];
        after.hands[0].hit = [0.7, 0.9];
        let cases = [
            (0, 1),
            (gcd, gcd - 1),
            (gcd / 2, gcd / 3),
            (gcd / 3, gcd / 2),
        ];
        let reference =
            cases.map(|(active, cut)| before.split(&after, gcd, active, cut, 0, 1).unwrap());
        let (before, after) = (before.with_gcd(gcd), after.with_gcd(gcd));
        for ((active, cut), expected) in cases.into_iter().zip(reference) {
            assert_eq!(
                before.split(&after, gcd, active, cut, 0, 1).unwrap(),
                expected
            );
        }
    }

    #[test]
    fn damage_pieces_keep_the_original_phase_across_enrage_and_stack_changes() {
        let mut before = synced();
        let mut after = synced();
        after.damage_rate = [12.5, 19.];
        for period in [3.6, 2.71828182] {
            for h in before.hands.iter_mut().chain(&mut after.hands) {
                h.period = period;
            }
            for (end, active, change) in WINDOWS {
                for bins in [1, 2, 7, 12, 24] {
                    for phase in 0..bins {
                        let pieces = |later: &WeaponWindow| {
                            let mut cuts = [0, active, change, end];
                            cuts.sort_unstable();
                            cuts.windows(2)
                                .map(|p| {
                                    let w = if p[0] < change { &before } else { later };
                                    w.damage_between(p[0], p[1], p[0] < active, phase, bins)
                                        .unwrap()
                                })
                                .sum::<f64>()
                        };
                        let joint = before.joint(end, active, phase, bins).unwrap().0;
                        let split = before
                            .split(&after, end, active, change, phase, bins)
                            .unwrap()
                            .0;
                        assert!((pieces(&before) - joint).abs() < 1e-10);
                        assert!((pieces(&after) - split).abs() < 1e-10);
                    }
                }
            }
        }
    }

    #[test]
    fn damage_between_integrates_exact_bin_edges_and_checks_bounds() {
        let w = synced();
        for bins in [1, 2, 4, 7, 24, 48, 255] {
            for phase in 0..bins {
                let start = 3_600_000 * u64::from(bins - 1 - phase) / u64::from(bins);
                for end in [0, start, start + 1, 7_200_001] {
                    assert_eq!(
                        w.can_swing(end, phase, bins).unwrap(),
                        w.damage_between(0, end, false, phase, bins).unwrap() > 0.
                    );
                }
            }
        }
        // Phase 1/4 puts the first pair uniformly in [1.8, 2.7) seconds.
        let at = |from, to| w.damage_between(from, to, false, 1, 4).unwrap();
        assert_eq!(at(0, 1_800_000), 0.);
        assert_eq!(at(1_800_000, 2_250_000), 18.);
        assert_eq!(at(2_700_000, 5_400_000), 0.);
        assert_eq!(at(2_250_000, 6_300_000), 54.);
        assert_eq!(at(123, 123), 0.);
        // Even when the endpoints are indistinguishable as doubles.
        let start = 3_600_000 * (1_u64 << 36) + 1_800_000;
        assert_eq!(at(start, start + 1), at(1_800_000, 1_800_001));
        for (from, to, phase, bins) in [(1, 0, 0, 1), (0, 1, 0, 0), (0, 1, 2, 2)] {
            assert_eq!(
                w.damage_between(from, to, true, phase, bins),
                Err(Error::Stats)
            );
        }
        assert_eq!(
            w.damage_between(0, u64::MAX, false, 0, 2),
            Err(Error::Overflow)
        );
    }

    #[test]
    fn split_preserves_joint_law_when_both_sides_are_identical() {
        let mut w = synced();
        for period in [3.6, 2.71828182] {
            for hand in &mut w.hands {
                hand.period = period;
            }
            for (micros, active, change) in WINDOWS {
                for bins in [1, 2, 7, 12, 24] {
                    for phase in 0..bins {
                        let (mean, expected) = w.joint(micros, active, phase, bins).unwrap();
                        let (damage, law) =
                            w.split(&w, micros, active, change, phase, bins).unwrap();
                        assert!((damage - mean).abs() < 1e-10);
                        let mut diff = BTreeMap::<_, f64>::new();
                        for (gain, p, dest) in expected {
                            *diff.entry((gain, dest)).or_default() += p;
                        }
                        for (gain, p, dest) in law {
                            assert!(p >= 0.);
                            *diff.entry((gain, dest)).or_default() -= p;
                        }
                        assert!(diff.values().all(|p| p.abs() < 1e-12));
                    }
                }
            }
        }
    }

    #[test]
    fn two_expiries_preserve_one_swing_phase_and_only_revalue_the_suffix() {
        let plain = synced();
        let mut avatar = synced();
        avatar.damage_rate = [12., 18.];
        let mut reck = synced();
        let mut both = synced();
        both.damage_rate = avatar.damage_rate;
        for w in [&mut reck, &mut both] {
            for hand in &mut w.hands {
                hand.gain *= 1.5;
            }
            w.gains = [0., 6., 3., 9.].map(|v| Rage::from_points(v).unwrap());
        }
        assert!(WeaponWindow::independent_buffs(
            &plain, &avatar, &reck, &both
        ));
        for (micros, enrage, cut) in WINDOWS {
            for other in [0, cut, micros - cut, micros] {
                for phase in 0..7 {
                    let (damage, law) = both
                        .split_buffs(&avatar, &reck, micros, enrage, [cut, other], phase, 7)
                        .unwrap();
                    let (_, expected) = reck.split(&plain, micros, enrage, cut, phase, 7).unwrap();
                    let (d, _) = avatar
                        .split(&plain, micros, enrage, other, phase, 7)
                        .unwrap();
                    assert_eq!(law, expected);
                    assert!((d - damage).abs() < 1e-10);
                }
            }
        }
        both.hands[0].hit[1] = 0.5;
        assert!(!WeaponWindow::independent_buffs(
            &plain, &avatar, &reck, &both
        ));
    }

    #[test]
    fn split_crosses_both_boundaries_in_short_and_long_windows() {
        let window = |gain, damage_rate| WeaponWindow {
            gcd: ShortGcd::default(),
            binned: BinnedGcd::default(),
            hands: [
                Weapon {
                    period: 2.,
                    hit: [1., 1.],
                    gain: 2. * gain,
                },
                Weapon {
                    period: 2.,
                    hit: [0., 1.],
                    gain,
                },
            ],
            gains: [0., 2. * gain, gain, 3. * gain].map(|r| Rage::from_points(r).unwrap()),
            damage_rate,
            damage: [damage_rate; 2],
        };
        let before = window(1., [10., 20.]);
        let after = window(5., [1., 3.]);
        // Phase 1/2 is certain to contain one pair that wraps to bin
        // zero. It can land before, between, or after the two boundaries.
        let (damage, law) = before
            .split(&after, 1_000_000, 750_000, 250_000, 1, 2)
            .unwrap();
        assert_eq!(damage, 2. * (0.25 * 20. + 0.5 * 3. + 0.25));
        let mut outcomes = BTreeMap::new();
        for (r, p, dest) in law {
            assert_eq!(dest, 0);
            *outcomes.entry(r.points() as u16).or_insert(0.) += p;
        }
        assert_eq!(outcomes, BTreeMap::from([(3, 0.25), (15, 0.5), (10, 0.25)]));
        // Uniform time to next swing in [0,2). There are three pairs
        // in [0,1) and two otherwise. The 1.5 and 3.25 s cuts divide
        // the second case at 1.25 and 1.5. Before: gain 2 or 3. After: 10 or 15.
        for (enraged, change, expected, gains) in [
            (
                3_250_000,
                1_500_000,
                1.5 * 20. + 1.75 * 3. + 1.75,
                [28, 18, 13, 25],
            ),
            (
                1_500_000,
                3_250_000,
                1.5 * 20. + 1.75 * 10. + 1.75,
                [15, 5, 13, 12],
            ),
        ] {
            let (damage, law) = before
                .split(&after, 5_000_000, enraged, change, 0, 1)
                .unwrap();
            assert_eq!(damage, expected);
            let mut probabilities = BTreeMap::<_, f64>::new();
            for (gain, p, dest) in law {
                assert_eq!(dest, 0);
                *probabilities.entry(gain).or_default() += p;
            }
            assert_eq!(probabilities.len(), 4);
            for (gain, p) in gains.into_iter().zip([0.5, 0.125, 0.125, 0.25]) {
                assert_eq!(
                    probabilities[&Rage::from_points(f64::from(gain)).unwrap()],
                    p
                );
            }
        }
    }

    #[test]
    fn split_rejects_mismatched_speed_and_invalid_intervals() {
        let before = synced();
        let mut after = synced();
        for (micros, enraged, change, phase, bins) in [
            (0, 0, 0, 0, 1),
            (1, 2, 1, 0, 1),
            (1, 1, 2, 0, 1),
            (1, 0, 0, 0, 0),
            (1, 0, 0, 2, 2),
        ] {
            assert_eq!(
                before.split(&after, micros, enraged, change, phase, bins),
                Err(Error::Stats)
            );
        }
        assert_eq!(
            before.split(&after, u64::MAX, 0, 1, 0, 2),
            Err(Error::Overflow)
        );
        after.hands[0].period = 2.;
        assert_eq!(before.split(&after, 2, 1, 1, 0, 1), Err(Error::Stats));
        after.hands[1].period = 2.;
        assert_eq!(before.split(&after, 2, 1, 1, 0, 1), Err(Error::Stats));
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
    fn two_phase_bins_exclude_adjacent_swings_without_changing_the_mean() {
        let w = synced();
        let adjacent = |bins| {
            let hits = |i| {
                w.joint(1_500_000, 1_500_000, i, bins)
                    .unwrap()
                    .1
                    .filter(|(r, _, _)| *r != Rage::default())
            };
            let mut first = 0.;
            let mut pair = 0.;
            for i in 0..bins {
                for (_, p, j) in hits(i) {
                    let mass = p / f64::from(bins);
                    first += mass;
                    pair += mass * hits(j).map(|(_, q, _)| q).sum::<f64>();
                }
            }
            assert!((first - 1.5 / 3.6).abs() < 1e-12);
            pair
        };
        assert!((adjacent(1) - (1.5_f64 / 3.6).powi(2)).abs() < 1e-12);
        assert_eq!(adjacent(2), 0.);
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
