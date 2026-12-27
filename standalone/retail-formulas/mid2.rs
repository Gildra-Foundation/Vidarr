//! Native MID2 Venomcursed armor and the selected five Omnium runes.
//! The caller decides which hits and auras are eligible in its rotation.
use crate::{enchants::Proc, MID2 as M};
use retail_combat::{trials::Stream, Error, Ms};
use std::collections::VecDeque;
/// Level 344 sources of 1307906 on the MID2 Hunter. Jewelry scales
/// separately, but all contributors share a single 1307910 rating change.
#[derive(Clone, Copy)]
pub struct VenomSources {
    pub armor_and_weapon: u8,
    pub necklace: bool,
}
impl VenomSources {
    pub fn ratings(self) -> Result<(i32, i32), Error> {
        if self.armor_and_weapon > 2 || (self.armor_and_weapon == 0 && !self.necklace) {
            return Err(Error::Unsupported);
        }
        let weight = f64::from(self.armor_and_weapon) + if self.necklace { M.jewelry } else { 0. };
        Ok(((M.crit_value * weight) as i32, (M.penalty * weight) as i32))
    }
}
impl From<u8> for VenomSources {
    fn from(armor_and_weapon: u8) -> Self {
        Self {
            armor_and_weapon,
            necklace: false,
        }
    }
}

#[test]
fn shared_critical_strike_uses_jewelry_scaling_before_truncation() {
    let with_neck = |armor_and_weapon| {
        VenomSources {
            armor_and_weapon,
            necklace: true,
        }
        .ratings()
    };
    assert_eq!(with_neck(0).unwrap(), (550, -91));
    assert_eq!(with_neck(1).unwrap(), (927, -154));
    assert_eq!(with_neck(2).unwrap(), (1305, -217));
    assert!(with_neck(3).is_err());
    assert!(VenomSources::from(0).ratings().is_err());
    assert_eq!(
        VenomSources::from(1).ratings().unwrap(),
        (M.leg_up, M.leg_down)
    );
    assert_eq!(
        VenomSources::from(2).ratings().unwrap(),
        (M.double_up, M.double_down)
    );
}

pub struct Rule {
    pub hunter_mail: f64,
    pub crit_value: f64,
    pub penalty: f64,
    pub jewelry: f64,
    pub leg_up: i32,
    pub leg_down: i32,
    pub double_up: i32,
    pub double_down: i32,
    pub neck_up: i32,
    pub neck_down: i32,
    pub rate: f64,
    pub duration: Ms,
    pub diamond: f64,
    pub lining: u32,
    pub rune_rate: f64,
    pub rune_duration: Ms,
    pub cap: usize,
    pub mastery: f64,
    pub fire: f64,
    pub tick: f64,
    pub dot: Ms,
    pub period: Ms,
}
// Per-stat table coordinates: two leg states and three necklace states.
// Mastery adds one axis for the number of unexpired rune stacks.
pub fn delta(stat: usize, coord: usize) -> f64 {
    let legs = if coord % 2 == 0 {
        0
    } else if stat == 0 {
        M.leg_up
    } else {
        M.leg_down
    };
    let neck = match coord / 2 % 3 {
        0 => 0,
        1 => M.neck_down,
        _ => M.neck_up,
    };
    f64::from(legs + neck) + (M.mastery * (coord / 6) as f64).floor()
}
/// Independent level-344 drivers on the plate and jewelry control.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Hash)]
pub struct Venomcursed {
    pub legs: bool,
    pub neck: bool,
}
impl Venomcursed {
    pub const BOTH: Self = Self {
        legs: true,
        neck: true,
    };
    pub fn active(self) -> bool {
        self.legs || self.neck
    }
}
pub struct Armor {
    sources: Venomcursed,
    pub legs: Proc,
    pub neck: Proc,
    chosen: usize,
    rng: Stream,
    pub rune: Option<Rune>,
}
impl Armor {
    pub fn new(seed: u64, trial: u64, rune: bool) -> Self {
        Self::with_sources(seed, trial, rune, Venomcursed::BOTH)
    }
    pub fn with_sources(seed: u64, trial: u64, rune: bool, sources: Venomcursed) -> Self {
        Self {
            sources,
            legs: Proc::for_trigger(seed, trial, 1307906),
            neck: Proc::for_trigger(seed, trial, 1317582),
            chosen: 0,
            rng: Stream::new(seed ^ 1317581, trial),
            rune: rune.then(|| Rune::new(seed, trial)),
        }
    }
    pub fn coord(&self, now: Ms, stat: usize) -> usize {
        let legs = usize::from(now < self.legs.end);
        let neck = if now >= self.neck.end {
            0
        } else if self.chosen == stat {
            4
        } else {
            2
        };
        let n = if stat == 2 {
            self.rune.as_ref().map_or(0, |r| r.stacks.len())
        } else {
            0
        };
        legs + neck + 6 * n
    }
    pub fn next(&self, now: Ms) -> Ms {
        [self.legs.end, self.neck.end]
            .into_iter()
            .filter(|&t| t > now)
            .min()
            .unwrap_or(Ms::MAX)
            .min(self.rune.as_ref().map_or(Ms::MAX, Rune::next))
    }
    pub fn attempt(&mut self, now: Ms) -> Result<(), Error> {
        for (i, p) in [&mut self.legs, &mut self.neck].into_iter().enumerate() {
            if ![self.sources.legs, self.sources.neck][i] {
                continue;
            }
            let carry = p.end.saturating_sub(now).min(M.duration * 3 / 10);
            if p.trigger(M.rate, M.duration, now)? {
                p.end += carry;
                if i == 1 {
                    self.chosen =
                        usize::from(self.rng.roll(0.5)) + 2 * usize::from(self.rng.roll(0.5));
                }
            }
        }
        Ok(())
    }
}
pub struct Rune {
    clock: Proc,
    stacks: VecDeque<Ms>,
    applied: u32,
    adds: VecDeque<Ms>,
    rng: Stream,
    next_tick: Ms,
    end: Ms,
    pub hits: u32,
    pub uptime: Ms,
}
impl Rune {
    pub(crate) fn stacks(&self) -> usize {
        self.stacks.len()
    }
    pub(crate) fn next_application(&self) -> Option<Ms> {
        self.adds.front().copied()
    }
    pub(crate) fn grants(&self) -> u32 {
        self.applied
    }
    pub(crate) fn new(seed: u64, trial: u64) -> Self {
        Self {
            clock: Proc::for_trigger(seed, trial, 1279599),
            rng: Stream::new(seed ^ 1287771, trial),
            stacks: Default::default(),
            applied: 0,
            adds: Default::default(),
            next_tick: Ms::MAX,
            end: 0,
            hits: 0,
            uptime: 0,
        }
    }
    pub(crate) fn next(&self) -> Ms {
        self.next_tick
            .min(self.adds.front().copied().unwrap_or(Ms::MAX))
            .min(self.stacks.front().copied().unwrap_or(Ms::MAX))
    }
    pub fn advance(&mut self, now: Ms) -> bool {
        while self.stacks.front() == Some(&now) {
            self.stacks.pop_front();
        }
        while self.adds.front() == Some(&now) {
            self.adds.pop_front();
            if self.stacks.len() < M.cap {
                self.stacks.push_back(now + M.rune_duration);
                self.applied += 1;
            }
        }
        if self.next_tick != now {
            return false;
        }
        self.next_tick = if now + M.period <= self.end {
            now + M.period
        } else {
            Ms::MAX
        };
        true
    }
    pub fn attempt(&mut self, now: Ms, enemy: bool) -> Result<bool, Error> {
        if !self.clock.trigger(M.rune_rate, M.rune_duration, now)? {
            return Ok(false);
        }
        let at = now + self.rng.delay(30, 5, 1, 100);
        let index = self.adds.partition_point(|&t| t <= at);
        self.adds.insert(index, at);
        if enemy {
            self.hits += 1;
            if self.next_tick == Ms::MAX {
                self.next_tick = now + M.period;
                self.end = now + M.dot;
            } else {
                self.end = self.next_tick + M.dot;
            }
        }
        Ok(enemy)
    }
    pub fn account(&mut self, now: Ms, until: Ms) {
        if !self.stacks.is_empty() {
            self.uptime += until - now;
        }
    }
}
#[test]
fn separate_stat_axes() {
    assert_eq!(delta(0, 3), 304.);
    assert_eq!(delta(1, 5), 371.);
    assert_eq!(delta(2, 6 * 5 + 3), 256.);
    let mut r = Rune::new(1, 1);
    r.adds.extend([329, 4558]);
    assert_eq!(r.grants(), 0);
    r.advance(329);
    assert_eq!(r.grants(), 1);
    r.advance(4558);
    assert_eq!(r.stacks.len(), 2);
    r.advance(10329);
    assert_eq!(r.grants(), 2);
    assert_eq!(r.stacks.len(), 1);
}

#[test]
fn disabling_a_driver_preserves_the_other_random_stream() {
    for sources in [
        Venomcursed {
            legs: true,
            neck: false,
        },
        Venomcursed {
            legs: false,
            neck: true,
        },
    ] {
        let mut both = Armor::new(73, 5, false);
        let mut single = Armor::with_sources(73, 5, false, sources);
        for now in (0..240000).step_by(500) {
            both.attempt(now).unwrap();
            single.attempt(now).unwrap();
            for stat in 0..4 {
                let coord = both.coord(now, stat);
                assert_eq!(
                    single.coord(now, stat),
                    if sources.legs { coord % 2 } else { coord & !1 }
                );
            }
        }
        assert!(both.legs.end > 0 && both.neck.end > 0);
    }
}
