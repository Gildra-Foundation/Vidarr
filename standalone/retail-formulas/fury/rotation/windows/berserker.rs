//! Berserk changes strength, never the action law. Contract conditional
//! rewards on the solved cooldown product, retaining the joint measure
//! with rage, cooldowns, Enrage, weapon phase and remaining bleed time.
use super::super::Action;
use super::{Failure, Mode, Model, Reward, State, TERMS};
use crate::{
    markov::{self, cycle::Balance},
    spell, Error, Lifetime,
};

#[derive(Debug, Default, Clone, Copy, PartialEq)]
pub struct BerserkerRates {
    pub mean_stacks: f64,
    pub uptime: f64,
    /// Successful stacks, including three per manual grant at tier III.
    pub granted_per_second: f64,
    /// Denominator is total time, including time outside Recklessness.
    pub rampage_reck_per_second: f64,
}

// sc_warrior.cpp:5793-5798. The first strike is immediate.
const LAG: u64 = 1000;

#[derive(Clone, Copy, Default, PartialOrd, Ord, PartialEq, Eq)]
struct Mark {
    // At a regular GCD boundary, bit k is the independent stack
    // granted (k+1) GCDs minus LAG ago. Expiry is asynchronous.
    previous: u16,
    manual_left: u64,
    bleed_left: u64,
}

#[derive(Clone, Copy)]
struct Clock {
    unit: u64,
    duration: u64,
    manual: u8,
    cap: u8,
}

#[derive(Clone, Copy)]
struct Interval {
    clock: Clock,
    mark: Mark,
    delayed: bool,
    granted: u8,
}

impl Clock {
    fn new(model: &Model, manual: u8) -> Result<Self, Failure> {
        let buff = spell(1269349).ok_or(Error::Entry)?;
        let Some(Lifetime::Finite(ms)) = buff.timing.duration else {
            return Err(Error::Entry.into());
        };
        let duration = ms * 1000;
        let cap = u8::try_from(buff.max_stacks.ok_or(Error::Entry)?).map_err(|_| Error::Entry)?;
        let unit = model.strikes.gcd_us;
        let icd = spell(1269308)
            .and_then(|s| s.timing.internal_ms)
            .ok_or(Error::Entry)?
            * 1000;
        // A manual grant suppresses the delayed grant in this row only
        // (buff.cpp:822-824). The previous grant cannot block a manual one.
        if icd <= LAG
            || unit < icd + LAG
            || duration <= unit
            || (duration + LAG - 1) / unit >= u16::BITS as u64
            || model.rampage_delay[0] != 0
            || model.rampage_delay[1..].iter().any(|&us| us <= LAG)
            || model
                .bleed
                .is_some_and(|b| b.period_us <= unit || b.duration_us % b.period_us != 0)
        {
            return Err(Error::Stats.into());
        }
        Ok(Self {
            unit,
            duration,
            cap,
            manual,
        })
    }

    fn keep(self, offset: u64) -> u16 {
        let ages = (self.duration + LAG - 1 - offset) / self.unit;
        (1u16 << ages) - 1
    }

    fn interval(self, mut mark: Mark, manual: u8, rampage: bool) -> Result<Interval, Failure> {
        if manual > 0 {
            if mark.manual_left != 0 || manual != self.manual {
                return Err(markov::Error::InvalidLaw.into());
            }
            mark.manual_left = self.duration;
        }
        let delayed = rampage && manual == 0;
        let window = Interval {
            clock: self,
            mark,
            delayed,
            granted: manual + u8::from(delayed),
        };
        // These are the only possible maxima. Do not silently truncate
        // an overflowing asynchronous packet on unsupported haste ranges.
        if window.count(0) > self.cap || window.count(LAG) > self.cap {
            return Err(Error::Stats.into());
        }
        Ok(window)
    }
}

impl Interval {
    fn count(self, t: u64) -> u8 {
        let old = (self.mark.previous & self.clock.keep(t)).count_ones() as u8;
        old + u8::from(self.delayed && t >= LAG)
            + self.clock.manual * u8::from(self.mark.manual_left > t)
    }

    fn next(self, bleed_left: u64) -> Mark {
        Mark {
            previous: ((self.mark.previous << 1) | u16::from(self.delayed)) & self.clock.keep(0),
            manual_left: self.mark.manual_left.saturating_sub(self.clock.unit),
            bleed_left,
        }
    }

    // All previous Rampage packets expire at the same offset modulo
    // one GCD. This fixed partition integrates the piecewise constants.
    fn cuts(self, change: u64, enrage: u64) -> [u64; 7] {
        let g = self.clock.unit;
        let mut cuts = [
            0,
            g,
            change.min(g),
            enrage.min(g),
            self.mark.manual_left.min(g),
            if self.delayed { LAG } else { 0 },
            (self.clock.duration + LAG - 1) % g + 1,
        ];
        cuts.sort_unstable();
        cuts
    }
}

// One slot per direct damage reward. Identify the selected action
// from the actual row, including the leading manual resource grant.
pub(in crate::fury::rotation) const HITS: [(Action, Reward, Reward); 7] = [
    (
        Action::Bloodthirst,
        Reward::BloodthirstPerSecond,
        Reward::BloodthirstDps,
    ),
    (
        Action::Bloodbath,
        Reward::BloodbathPerSecond,
        Reward::BloodbathDps,
    ),
    (
        Action::RagingBlow,
        Reward::RagingBlowPerSecond,
        Reward::RagingBlowDps,
    ),
    (
        Action::CrushingBlow,
        Reward::CrushingBlowPerSecond,
        Reward::CrushingBlowDps,
    ),
    (
        Action::Rampage,
        Reward::RampagePerSecond,
        Reward::RampageDps,
    ),
    (
        Action::Whirlwind,
        Reward::WhirlwindPerSecond,
        Reward::WhirlwindDps,
    ),
    (
        Action::Execute,
        Reward::ExecutePerSecond,
        Reward::ExecuteDps,
    ),
];

pub(super) fn measure(
    balance: &mut Balance<State, Mode, TERMS>,
    models: &[Model],
    prepare: impl Fn(bool, bool, u8) -> Result<Model, Failure>,
    manual: u8,
) -> Result<(BerserkerRates, [f64; 2]), Failure> {
    let c = Clock::new(&models[0], manual)?;
    let table = models
        .iter()
        .map(|m| {
            (1..=c.cap)
                .map(|k| prepare(m.recklessness, m.avatar, k))
                .collect::<Result<Vec<_>, _>>()
        })
        .collect::<Result<Vec<_>, _>>()?;
    let at = |index: usize, k: u8| {
        if k == 0 {
            &models[index]
        } else {
            &table[index][usize::from(k - 1)]
        }
    };
    // At the cut only packets younger than duration survive. There
    // are no late manual grants. The full joint check also establishes
    // that no Bloodbath time has been lost at the boundary.
    let memory = (c.duration + LAG).div_ceil(c.unit) as usize;
    // Keep every reward-relevant buff in the memo key, including the
    // charges consumed by Bloodbath and the preceding Bloodthirst crit. Each
    // state still contributes to its own outgoing distribution.
    let mut group = None;
    let mut memo: [Vec<((u64, bool, u8, u8, u16, u16), Mark, [f64; 14])>; HITS.len()] =
        std::array::from_fn(|_| Vec::new());
    // The bleed has already been proved absent at every accelerated
    // cut. Only packet ages affect the exit distribution, and computing
    // their new mask needs neither damage multipliers nor tick rewards.
    let boundary = |_: State, m: Mode, r: &[f64; TERMS], mark: Mark| {
        let rampage = r[Reward::RampagePerSecond as usize] > 0.;
        Ok::<_, Failure>(c.interval(mark, m.berserk_stacks, rampage)?.next(0))
    };
    let rewards =
        balance.observe_regular(Mark::default(), memory, boundary, |s, m, r, d, mark| {
            if d != 1 {
                return Err(Failure::from(markov::Error::InvalidLaw));
            }
            let slot = HITS
                .iter()
                .position(|&(_, count, _)| r[count as usize] > 0.)
                .ok_or(Error::Entry)?;
            if group != Some((m, mark)) {
                group = Some((m, mark));
                for bucket in &mut memo {
                    bucket.clear();
                }
            }
            let key = (
                s.enrage.min(c.unit + 1),
                s.hack > 0,
                s.weapon_phase,
                s.blood.damage_stacks(HITS[slot].0),
                s.blood.periodic_age(),
                if HITS[slot].0 == Action::Rampage {
                    s.wrath_age
                } else {
                    0
                },
            );
            let bucket = &mut memo[slot];
            if let Some(&(_, next, rewards)) = bucket.iter().find(|row| row.0 == key) {
                return Ok((next, rewards));
            }
            let action = HITS[slot].0;
            let rampage = action == Action::Rampage;
            let window = c.interval(mark, m.berserk_stacks, rampage)?;
            let (after, change) = m.expiry.unwrap_or((m.current, u64::MAX));
            let terms = |t| at(if t < change { m.current } else { after }, window.count(t));
            let first = terms(0);
            let mut out = [0.; 14];
            for e in first
                .effects_at(s, Some(action), terms)?
                .iter()
                .filter(|e| e.probability > 0.)
            {
                let p = e.probability;
                out[slot] += p * e.damage * first.physical;
                for pair in window.cuts(change, e.enrage).windows(2) {
                    let (a, b) = (pair[0], pair[1]);
                    if a == b {
                        continue;
                    }
                    let n = window.count(a);
                    let seconds = p * (b - a) as f64 / 1e6;
                    out[7] += p
                        * first.physical
                        * terms(a).autos.damage_between(
                            a,
                            b,
                            a < e.enrage,
                            s.weapon_phase,
                            first.weapon_bins,
                        )?;
                    out[8] += seconds * f64::from(n);
                    out[9] += seconds * f64::from(n > 0);
                }
            }
            out[10] = f64::from(window.granted);
            out[11] = f64::from(rampage && first.recklessness);
            // Each regular GCD is shorter than one tick. Applications add an
            // integer number of periods, so only a live prior bleed can tick.
            let mut left = 0;
            if let Some(b) = first.bleed {
                let t = if mark.bleed_left > 0 {
                    (mark.bleed_left - 1) % b.period_us + 1
                } else {
                    b.period_us
                };
                let tick = terms(t.min(c.unit));
                let (remaining, [damage, ticks]) =
                    tick.bleed_reward(s, r, mark.bleed_left, c.unit, 1, None)?;
                left = remaining;
                out[12] = damage;
                out[13] = ticks;
            }
            let next = window.next(left);
            bucket.push((key, next, out));
            Ok((next, out))
        })?;
    let r = &mut balance.rates.per_second;
    let stats = BerserkerRates {
        mean_stacks: rewards[8],
        uptime: rewards[9],
        granted_per_second: rewards[10],
        rampage_reck_per_second: rewards[11],
    };
    let expected_ticks = models[0].bleed.map_or(0., |b| {
        r[Reward::BloodbathPerSecond as usize] * (b.duration_us / b.period_us) as f64
    });
    if (expected_ticks - rewards[13]).abs() > 1e-10
        || (stats.mean_stacks - stats.granted_per_second * c.duration as f64 / 1e6).abs() > 1e-8
        || stats.uptime > 1. + 1e-10
        || stats.uptime > stats.mean_stacks + 1e-10
        || stats.rampage_reck_per_second > r[Reward::RampagePerSecond as usize] + 1e-10
    {
        return Err(markov::Error::InvalidLaw.into());
    }
    for (i, (_, _, damage)) in HITS.into_iter().enumerate() {
        r[damage as usize] = rewards[i];
    }
    r[Reward::WeaponDps as usize] = rewards[7];
    Ok((stats, [rewards[12], rewards[13]]))
}

#[cfg(test)]
mod tests {
    use super::*;
    const CLOCK: Clock = Clock {
        unit: 1_200_000,
        duration: 8_000_000,
        cap: 10,
        manual: 3,
    };

    #[test]
    fn manual_icd_blocks_only_the_simultaneous_grant() {
        let w = CLOCK.interval(Mark::default(), 3, true).unwrap();
        assert_eq!(w.granted, 3);
        assert_eq!([0, LAG, 300_000, 900_000].map(|t| w.count(t)), [3; 4]);
        let after = CLOCK.interval(w.next(2), 0, true).unwrap();
        assert_eq!(after.granted, 1);
        assert_eq!(
            [0, LAG - 1, LAG, 300_000].map(|t| after.count(t)),
            [3, 3, 4, 4]
        );
        assert_eq!(after.next(0).previous, 1);
    }

    #[test]
    fn expiry_of_a_previous_packet_does_not_refresh_on_rampage() {
        let mark = Mark {
            previous: 1 << 5,
            manual_left: 800_000,
            bleed_left: 0,
        };
        let w = CLOCK.interval(mark, 0, true).unwrap();
        assert_eq!(
            [0, 300_000, 799_999, 800_000, 800_999, 801_000, 900_000].map(|t| w.count(t)),
            [4, 5, 5, 2, 2, 1, 1]
        );
        assert_eq!(w.next(0).previous, 1);
        assert_eq!(w.next(0).manual_left, 0);
        let full = Clock {
            unit: 1_000_000,
            ..CLOCK
        };
        let overflow = Mark {
            previous: 255,
            ..Mark::default()
        };
        assert!(full.interval(overflow, 3, false).is_err());
    }

    #[test]
    fn right_boundary_and_shift_agree_for_every_mask() {
        for unit in [900_000, 1_000_000, 1_222_202, 1_333_500, 1_500_000] {
            let c = Clock { unit, ..CLOCK };
            for previous in 0..=c.keep(0) {
                for rampage in [true, false] {
                    let mark = Mark {
                        previous,
                        ..Mark::default()
                    };
                    let w = c.interval(mark, 0, rampage).unwrap();
                    let n = c.interval(w.next(0), 0, false).unwrap();
                    assert_eq!(w.count(unit), n.count(0));
                    for t in [0, LAG, unit - 1, unit] {
                        let old = (1..=16)
                            .filter(|k| {
                                previous & (1 << (k - 1)) != 0 && k * unit + t < c.duration + LAG
                            })
                            .count();
                        assert_eq!(w.count(t) as usize, old + usize::from(rampage && t >= LAG));
                    }
                }
            }
        }
    }
}
