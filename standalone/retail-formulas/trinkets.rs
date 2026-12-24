//! Item-local timelines. The combat module supplies eligible events and
//! reads active stacks without scheduling idle ticks for passive effects.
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
    end: Ms,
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
            end: 0,
            starts: 0,
            refreshes: 0,
            uptime: 0,
            stack_ms: 0,
        }
    }
    pub fn stacks(&self, now: Ms) -> usize {
        if now >= self.end {
            0
        } else {
            self.stacks
        }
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
        if now >= self.end {
            self.starts += 1;
            self.stacks = 0;
        } else {
            self.refreshes += 1;
        }
        self.stacks = (self.stacks + 1).min(ESSENCE_CAP);
        self.end = now + ESSENCE_DURATION;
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
        let elapsed = until.min(self.end).saturating_sub(now);
        self.uptime += elapsed;
        self.stack_ms += elapsed * self.stacks as Ms;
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
    assert_eq!(g.stacks(15010), 0);
}
