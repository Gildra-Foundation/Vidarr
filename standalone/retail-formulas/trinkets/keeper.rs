//! Keeper's Seething Core on the archived level-90 Slayer (Live 69587).
//! retail_search.fury90_keeper checks these inputs against the pinned DBC.
use retail_combat::{rppm::RealPpm, trials::Stream, Error, Ms};
use std::collections::VecDeque;

pub const ITEM: u32 = 270165;
pub const LEVEL: u32 = 321;
pub const CAP: usize = 10;
const DRIVER: u64 = 1292065;
const RATE: f64 = 6.;
const DURATION: Ms = 12000;
// Spell 1292065#1, scaling class -7. Keep fractional points until all
// stacks and the 1292065#2 overlap bonus have been combined.
const HASTE: f64 = 0.44225 * (317.656463623046875 * 0.856210407);

/// Haste rating to add before secondary diminishing returns.
pub fn rating(stacks: usize) -> f64 {
    let mult = if stacks >= 2 { 1.2 } else { 1. };
    (HASTE * stacks.min(CAP) as f64 * mult + 0.001).trunc()
}

pub struct Keeper {
    clock: RealPpm,
    proc_rng: Stream,
    delay_rng: Stream,
    apply: Ms,
    pending: usize,
    ends: VecDeque<Ms>,
    active: usize,
    pub starts: u32,
    pub refreshes: u32,
}

impl Keeper {
    pub fn new(seed: u64, trial: u64) -> Self {
        Self {
            clock: RealPpm::default(),
            proc_rng: Stream::new(seed ^ DRIVER, trial),
            delay_rng: Stream::new(seed ^ 1295582, trial),
            apply: Ms::MAX,
            pending: 0,
            ends: VecDeque::with_capacity(CAP),
            active: 0,
            starts: 0,
            refreshes: 0,
        }
    }

    fn expire(&mut self, now: Ms) {
        while self.ends.front().is_some_and(|&end| end <= now) {
            self.ends.pop_front();
            self.active -= 1;
            if self.active == 0 {
                self.ends.clear();
                break;
            }
        }
    }

    /// Advance to the current combat event before selecting the haste clock.
    pub fn stacks(&mut self, now: Ms) -> usize {
        if self.pending > 0 && self.apply <= now {
            self.expire(self.apply);
            if self.active == 0 {
                self.starts += 1;
            } else {
                self.refreshes += 1;
            }
            // SimC buff.cpp:2479-2502 queues asynchronous expirations even
            // when the stack count is capped. No older application is extended.
            let end = self.apply + DURATION;
            self.ends.extend(std::iter::repeat_n(end, self.pending));
            self.active = (self.active + self.pending).min(CAP);
            self.pending = 0;
            self.apply = Ms::MAX;
        }
        self.expire(now);
        self.active
    }

    /// Earliest application or expiry. Focus has no periodic tick.
    pub fn next(&self) -> Ms {
        self.ends
            .front()
            .map_or(self.apply, |&end| end.min(self.apply))
    }

    /// Call on landed swings, direct attacks and eligible proc hits. The
    /// result signals a successful roll. The aura applies after a short delay.
    pub fn attempt(&mut self, now: Ms) -> Result<bool, Error> {
        if !self
            .clock
            .attempt(now, RATE, 0, true, |p| self.proc_rng.roll(p))?
        {
            return Ok(false);
        }
        self.stacks(now);
        if self.pending == 0 {
            // sim.cpp:1490 and buff.cpp:2138-2171. Procs during the aura
            // delay share its application time and the same expiry.
            // This simulator advances in whole milliseconds.
            let delay = self.delay_rng.delay(30, 5, 0, Ms::MAX).max(1);
            self.apply = now
                .checked_add(delay)
                .filter(|&t| t <= Ms::MAX - DURATION)
                .ok_or(Error::Duration)?;
        }
        self.pending += 1;
        Ok(true)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn native_rating_rounds_once_after_the_threshold() {
        let expected = [
            0., 120., 288., 433., 577., 721., 866., 1010., 1154., 1299., 1443.,
        ];
        for (n, v) in expected.iter().enumerate() {
            assert_eq!(rating(n), *v);
        }
        assert_eq!(rating(CAP + 1), expected[CAP]);
    }

    #[test]
    fn replay_native_focus_applications_and_independent_expiry() {
        // M70, debug=1, seed 301901. Times are aura applications, after delay.
        let mut k = Keeper::new(1, 0);
        for (t, count) in [(18345, 1), (19852, 2), (22116, 3), (24350, 4), (26637, 5)] {
            k.pending = 1;
            k.apply = t;
            assert_eq!(k.stacks(t - 1), count - 1);
            assert_eq!(k.stacks(t), count);
        }
        assert_eq!((k.starts, k.refreshes), (1, 4));
        assert_eq!(k.next(), 30345);
        assert_eq!(k.stacks(30345), 4);
        assert_eq!(k.stacks(36350), 1);
        assert_eq!(rating(k.active), 120.);
        assert_eq!(k.stacks(38637), 0);
        assert_eq!(k.next(), Ms::MAX);
    }

    #[test]
    fn repeated_hits_at_one_timestamp_roll_only_once() {
        let mut k = Keeper::new(17, 1);
        assert!(!k.attempt(0).unwrap());
        let t = (1..=20)
            .map(|i| i * 3500)
            .find(|&t| k.attempt(t).unwrap())
            .unwrap();
        assert!(!k.attempt(t).unwrap());
        assert_eq!(k.stacks(t), 0);
        let applied = k.next();
        assert!(applied > t);
        assert_eq!(k.stacks(applied), 1);
        assert_eq!(k.next(), applied + DURATION);
        assert_eq!(k.attempt(t - 1), Err(Error::NonAdvancing));
    }

    #[test]
    fn simultaneous_applications_expire_together_and_never_exceed_cap() {
        let mut k = Keeper::new(1, 0);
        k.pending = CAP - 1;
        k.apply = 100;
        assert_eq!(k.stacks(100), CAP - 1);
        k.pending = 2;
        k.apply = 300;
        assert_eq!(k.stacks(300), CAP);
        assert_eq!(k.next(), 12100);
        assert_eq!(k.stacks(12100), 1);
        assert_eq!(k.next(), 12300);
        assert_eq!(k.stacks(12300), 0);
        assert_eq!(k.next(), Ms::MAX);
    }
}
