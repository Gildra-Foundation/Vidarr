//! Item-local timelines. The combat module supplies eligible events and
//! reads active stacks without scheduling idle ticks for passive effects.
pub mod hunt;
pub mod keeper;

use crate::{enchants::Proc, ESSENCE_CAP, ESSENCE_DURATION, GAZE, GAZE_ICD, HEART};
use retail_combat::{Error, Ms};

pub struct Rule {
    pub id: u32,
    pub level: u32,
    pub driver: u32,
    pub rate: f64,
    pub value: f64,
    pub duration: Ms,
}

pub struct Heart(pub Proc);
impl Heart {
    pub fn new(seed: u64, trial: u64) -> Self {
        Self(Proc::for_trigger(seed, trial, HEART.driver))
    }
    pub fn stacks(&self, now: Ms) -> usize {
        self.0.end.saturating_sub(now).div_ceil(1000) as usize
    }
    pub fn crit(stacks: usize) -> f64 {
        (HEART.value * stacks as f64 / (HEART.duration / 1000) as f64).floor()
    }
    pub fn finish(&mut self, now: Ms, until: Ms, hit: bool) -> Result<(), Error> {
        if hit {
            self.0.trigger(HEART.rate, HEART.duration, now)?;
        }
        self.0.account(now, until);
        Ok(())
    }
}

pub struct Gaze {
    pub window: Proc,
    ready: Ms,
    refreshed: bool,
    stacks: usize,
    ends: [Ms; ESSENCE_CAP],
    head: usize,
    pub starts: u32,
    pub refreshes: u32,
    pub uptime: Ms,
    pub stack_ms: Ms,
}
impl Gaze {
    pub fn new(seed: u64, trial: u64) -> Self {
        Self {
            window: Proc::for_trigger(seed, trial, GAZE.driver),
            ready: 0,
            refreshed: false,
            stacks: 0,
            ends: [0; ESSENCE_CAP],
            head: 0,
            starts: 0,
            refreshes: 0,
            uptime: 0,
            stack_ms: 0,
        }
    }
    pub fn stacks(&mut self, now: Ms) -> usize {
        // Each gain expires independently, including simultaneous gains.
        while self.stacks > 0 && self.ends[self.head] <= now {
            self.head = (self.head + 1) % ESSENCE_CAP;
            self.stacks -= 1;
        }
        self.stacks
    }
    pub fn strength(stacks: usize) -> f64 {
        (GAZE.value * stacks as f64).floor()
    }
    fn hit(&mut self, now: Ms) {
        if now >= self.window.end || now < self.ready {
            return;
        }
        // A window refresh during ICD lets the next proc skip starting its ICD.
        self.ready = if self.refreshed { now } else { now + GAZE_ICD };
        self.refreshed = false;
        if self.stacks(now) == 0 {
            self.starts += 1;
        } else {
            self.refreshes += 1;
        }
        if self.stacks < ESSENCE_CAP {
            self.ends[(self.head + self.stacks) % ESSENCE_CAP] = now + ESSENCE_DURATION;
            self.stacks += 1;
        }
    }
    pub fn finish(
        &mut self,
        now: Ms,
        until: Ms,
        eligible: bool,
        class_hit: bool,
    ) -> Result<(), Error> {
        if class_hit {
            self.hit(now);
        }
        let carry = self
            .window
            .end
            .saturating_sub(now)
            .min(GAZE.duration * 3 / 10);
        if eligible && self.window.trigger(GAZE.rate, GAZE.duration, now)? {
            self.refreshed = carry > 0 && now < self.ready;
            self.window.end += carry;
        }
        self.window.account(now, until);
        let mut t = now;
        while t < until && self.stacks(t) > 0 {
            let end = until.min(self.ends[self.head]);
            self.uptime += end - t;
            self.stack_ms += (end - t) * self.stacks as Ms;
            t = end;
        }
        Ok(())
    }
}

#[test]
fn heart_refresh_restarts_decay() {
    let mut h = Heart::new(1, 1);
    h.0.end = 5447 + HEART.duration;
    for (now, crit) in [
        (5447, 757.),
        (6446, 757.),
        (6447, 694.),
        (7447, 630.),
        (15156, 189.),
        (17447, 0.),
    ] {
        assert_eq!(Heart::crit(h.stacks(now)), crit);
    }
    h.0.end = 15156 + HEART.duration;
    assert_eq!(h.stacks(15447), 12);
    assert_eq!(h.stacks(16156), 11);
}
#[test]
fn strength_survives_the_trigger_window() {
    let mut g = Gaze::new(1, 1);
    g.window.end = 12000;
    for t in [10, 100, 760, 1510, 2260, 3010, 12000] {
        g.hit(t);
    }
    assert_eq!(g.stacks(12000), 5);
    assert_eq!(Gaze::strength(5), 136.);
    assert_eq!(g.stacks(12010), 4);
    assert_eq!(g.stacks(15010), 0);
}

use crate::ULATEK as U;
use retail_combat::{rppm::RealPpm, trials::Stream};
use std::collections::VecDeque;
pub struct UlatekRule {
    pub level: u32,
    pub primary: f64,
    pub damage: f64,
    pub gain: f64,
    pub cap: usize,
    pub duration: Ms,
    pub cooldown: Ms,
    pub rate: f64,
    pub velocity: f64,
}
impl UlatekRule {
    pub fn strength(&self, n: usize) -> f64 {
        self.primary.floor() + (self.gain * n as f64).floor()
    }
}
/// The projectile payload is class-specific. Some actors resolve the
/// critical damage multiplier only on impact.
pub struct Ulatek<T = f64> {
    rng: Stream,
    clock: RealPpm,
    ready: Ms,
    end: Ms,
    stacks: usize,
    shots: VecDeque<(Ms, T)>,
    pub uses: u32,
    pub procs: u32,
    pub uptime: Ms,
    pub stacking: Ms,
}
impl<T> Ulatek<T> {
    pub fn new(seed: u64, trial: u64) -> Self {
        Self {
            rng: Stream::new(seed ^ 1297761, trial),
            clock: Default::default(),
            ready: 0,
            end: 0,
            stacks: 0,
            shots: Default::default(),
            uses: 0,
            procs: 0,
            uptime: 0,
            stacking: 0,
        }
    }
    pub fn activate(&mut self, now: Ms) {
        if now >= self.ready {
            self.ready = now + U.cooldown;
            self.end = now + U.duration;
            self.uses += 1;
            self.stacks = 0;
        }
    }
    pub(crate) fn remaining(&self, now: Ms) -> Ms {
        self.end.saturating_sub(now)
    }
    pub fn active(&self, now: Ms) -> Option<usize> {
        (now < self.end).then_some(self.stacks)
    }
    pub fn attempt(&mut self, now: Ms, haste: f64, damage: T, distance: f64) -> Result<(), Error> {
        if now < self.end
            && self
                .clock
                .attempt(now, U.rate * haste, 0, true, |p| self.rng.roll(p))?
        {
            self.procs += 1;
            self.stacks = (self.stacks + 1).min(U.cap);
            self.shots
                .push_back((now + ((distance / U.velocity * 1000.) as Ms).max(1), damage));
        }
        Ok(())
    }
    pub fn next(&self) -> Ms {
        self.shots.front().map_or(Ms::MAX, |s| s.0)
    }
    pub fn resolve(&mut self, now: Ms) -> Option<T> {
        if self.next() == now {
            self.shots.pop_front().map(|s| s.1)
        } else {
            None
        }
    }
    pub fn account(&mut self, now: Ms, until: Ms) {
        let span = until.min(self.end).saturating_sub(now);
        self.uptime += span;
        if self.stacks > 0 {
            self.stacking += span;
        }
    }
}
#[test]
fn use_window_does_not_cancel_damage_in_flight() {
    let mut u = Ulatek::new(1, 1);
    u.activate(0);
    u.attempt(19999, 100., 1000., 5.).unwrap();
    assert_eq!(u.active(19999), Some(1));
    assert_eq!(u.active(20000), None);
    assert_eq!(u.resolve(20332), Some(1000.));
    u.activate(89999);
    assert_eq!(u.uses, 1);
    u.activate(90000);
    assert_eq!(u.active(90000), Some(0));
    assert_eq!(U.strength(2), 586.);
}
