//! Rating procs shared by weapon slots. The driver owns one timer even
//! when both weapons have different ranks of the same enchantment.
use crate::{Error, WEAPON_RATINGS};
use retail_combat::{rppm::RealPpm, trials::Stream, Ms};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Stat {
    Mastery,
    Haste,
}
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct RatingProc {
    pub id: u32,
    pub trigger: u32,
    pub buff: u32,
    pub stat: Stat,
    pub rate: f64,
    pub duration: Ms,
    pub rating: f64,
}

#[derive(Default, Debug, PartialEq)]
pub struct Pair {
    pub mastery: Option<RatingProc>,
    pub haste: Option<RatingProc>,
}
impl Pair {
    pub fn prepare(ids: [Option<u32>; 2]) -> Result<Self, Error> {
        let mut rules = Self::default();
        for id in ids.into_iter().flatten() {
            let rule = WEAPON_RATINGS
                .iter()
                .find(|r| r.id == id)
                .ok_or(Error::Entry)?;
            let slot = match rule.stat {
                Stat::Mastery => &mut rules.mastery,
                Stat::Haste => &mut rules.haste,
            };
            if let Some(old) = slot {
                if (old.trigger, old.buff, old.rate, old.duration)
                    != (rule.trigger, rule.buff, rule.rate, rule.duration)
                {
                    return Err(Error::Entry);
                }
                old.rating += rule.rating;
                old.id = old.id.min(id);
            } else {
                *slot = Some(*rule);
            }
        }
        for r in [&mut rules.mastery, &mut rules.haste].into_iter().flatten() {
            r.rating = r.rating.floor();
        }
        Ok(rules)
    }
}

pub struct Proc {
    rng: Stream,
    timer: RealPpm,
    pub end: Ms,
    pub starts: u32,
    pub refreshes: u32,
    pub uptime: Ms,
}
impl Proc {
    pub fn new(seed: u64, trial: u64, rule: RatingProc) -> Self {
        Self::for_trigger(seed, trial, rule.trigger)
    }
    pub(crate) fn for_trigger(seed: u64, trial: u64, trigger: u32) -> Self {
        Self {
            rng: Stream::new(seed ^ 0x454e434800000000 ^ u64::from(trigger), trial),
            timer: Default::default(),
            end: 0,
            starts: 0,
            refreshes: 0,
            uptime: 0,
        }
    }
    pub fn attempt(&mut self, rule: RatingProc, now: Ms) -> Result<bool, retail_combat::Error> {
        self.trigger(rule.rate, rule.duration, now)
    }
    pub fn hunt(&mut self, now: Ms) -> Result<bool, retail_combat::Error> {
        self.trigger(crate::HUNT.rate, crate::HUNT.duration, now)
    }
    pub(crate) fn trigger(
        &mut self,
        rate: f64,
        duration: Ms,
        now: Ms,
    ) -> Result<bool, retail_combat::Error> {
        if !self
            .timer
            .attempt(now, rate, 0, true, |p| self.rng.roll(p))?
        {
            return Ok(false);
        }
        if now < self.end {
            self.refreshes += 1;
        } else {
            self.starts += 1;
        }
        self.end = now + duration;
        Ok(true)
    }
    pub fn account(&mut self, now: Ms, until: Ms) {
        self.uptime += until.min(self.end).saturating_sub(now);
    }
}

#[test]
fn same_driver_merges_before_rounding() {
    for high in [7983, 8041] {
        let amount = |a, b| {
            let pair = Pair::prepare([a, b]).unwrap();
            pair.mastery.or(pair.haste).unwrap().rating
        };
        assert_eq!(amount(Some(high), None), 125.);
        assert_eq!(amount(Some(high), Some(high)), 251.);
        assert_eq!(amount(Some(high - 1), Some(high)), 226.);
    }
    assert_eq!(
        Pair::prepare([Some(7983), Some(8041)]).unwrap(),
        Pair::prepare([Some(8041), Some(7983)]).unwrap()
    );
    assert!(Pair::prepare([None, Some(7967)]).is_err());
}

#[derive(Clone, Copy, Debug)]
pub struct HuntRule {
    pub trigger: u32,
    pub rate: f64,
    pub duration: Ms,
    pub rating: f64,
    pub mastery_share: f64,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum Hunt {
    Humanoid,
    Beast,
    Raid,
}
impl Hunt {
    pub fn start(self, seed: u64, trial: u64) -> (bool, Proc) {
        let mastery = match self {
            Self::Humanoid => true,
            Self::Beast => false,
            Self::Raid => {
                Stream::new(seed ^ 0x5241494452414345, trial).roll(crate::HUNT.mastery_share)
            }
        };
        (mastery, Proc::for_trigger(seed, trial, crate::HUNT.trigger))
    }
}

pub struct RiteRule {
    pub trigger: u32,
    pub rate: f64,
    pub duration: Ms,
    pub favor: f64,
    pub ranks: [(u32, f64); 2],
}
impl RiteRule {
    pub fn amount(&self, ids: [Option<u32>; 2]) -> Result<Option<f64>, Error> {
        let mut total = 0.;
        let mut count = 0;
        for id in ids.into_iter().flatten() {
            if let Some((_, value)) = self.ranks.iter().find(|r| r.0 == id) {
                // spell_query prints 120.999944 for the integral 121 rating.
                total += value.round();
                count += 1;
            }
        }
        if count == 0 {
            return Ok(None);
        }
        if count != ids.into_iter().flatten().count() {
            return Err(Error::Entry);
        }
        Ok(Some(total))
    }
}

pub struct Rite {
    clock: Proc,
    rng: Stream,
    pub ends: [Ms; 4],
    pub uptime: [Ms; 4],
}
impl Rite {
    pub fn new(seed: u64, trial: u64) -> Self {
        Self {
            clock: Proc::for_trigger(seed, trial, crate::RITE.trigger),
            rng: Stream::new(seed ^ 0x52495445, trial),
            ends: [0; 4],
            uptime: [0; 4],
        }
    }
    fn highest(&self, now: Ms, ratings: [f64; 4], amount: f64) -> usize {
        // Match secondary_ratings tie order. SimC removes crit before choosing.
        let rating = |i: usize| {
            ratings[i]
                + if i != 0 && self.ends[i] > now {
                    amount
                } else {
                    0.
                }
        };
        (0..3)
            .rev()
            .fold(3, |best, i| if rating(i) > rating(best) { i } else { best })
    }
    pub fn attempt(
        &mut self,
        now: Ms,
        ratings: [f64; 4],
        amount: f64,
    ) -> Result<bool, retail_combat::Error> {
        let r = &crate::RITE;
        if !self.clock.trigger(r.rate, r.duration, now)? {
            return Ok(false);
        }
        self.ends[0] = 0;
        let index = if self.rng.roll(r.favor) {
            self.highest(now, ratings, amount)
        } else {
            usize::from(self.rng.roll(0.5)) * 2 + usize::from(self.rng.roll(0.5))
        };
        self.ends[index] = self.clock.end;
        Ok(index == 1)
    }
    pub fn account(&mut self, now: Ms, until: Ms) {
        for (total, end) in self.uptime.iter_mut().zip(self.ends) {
            *total += until.min(end).saturating_sub(now);
        }
    }
}

#[test]
fn rite_favors_current_ratings_after_removing_crit() {
    let mut r = Rite::new(0, 0);
    let base = [652., 1015., 838., 139.];
    assert_eq!(r.highest(1, [0.; 4], 282.), 3);
    r.ends = [1000, 0, 1000, 0];
    assert_eq!(r.highest(1, base, 282.), 2);
    assert_eq!(r.highest(1, base, 141.), 1);
    assert_eq!(r.highest(1000, base, 282.), 1);
    assert_eq!(r.highest(1, [950., 1015., 838., 139.], 141.), 1);
    assert_eq!(
        crate::RITE.amount([Some(8688), Some(8689)]).unwrap(),
        Some(262.)
    );
    assert!(crate::RITE.amount([Some(8688), Some(8041)]).is_err());
}

pub struct RitualRule {
    pub trigger: u32,
    pub rate: f64,
    pub duration: Ms,
    pub rating: f64,
}
pub struct Ritual {
    clock: Proc,
    rng: Stream,
    pub ends: [Ms; 4],
}
impl Ritual {
    pub fn new(seed: u64, trial: u64) -> Self {
        Self {
            clock: Proc::for_trigger(seed, trial, crate::RITUAL.trigger),
            rng: Stream::new(seed ^ 0x53544f4e45, trial),
            ends: [0; 4],
        }
    }
    pub fn attempt(&mut self, now: Ms) -> Result<bool, retail_combat::Error> {
        let r = &crate::RITUAL;
        if !self.clock.trigger(r.rate, r.duration, now)? {
            return Ok(false);
        }
        let stat = usize::from(self.rng.roll(0.5)) * 2 + usize::from(self.rng.roll(0.5));
        self.ends[stat] = self.clock.end;
        Ok(stat == 1)
    }
    pub fn ratings(&self, now: Ms, base: [f64; 4]) -> [f64; 4] {
        std::array::from_fn(|i| {
            base[i]
                + if self.ends[i] > now {
                    crate::RITUAL.rating
                } else {
                    0.
                }
        })
    }
}
