//! Bite of Zul'jan, single target. Projectiles snapshot at launch.
//! One periodic cadence reads the number of unexpired poison applications.
use crate::ZULJAN as Z;
use retail_combat::{
    periodic::{Refresh, RefreshedTicks},
    rppm::RealPpm,
    trials::Stream,
    Error, Ms,
};
use std::collections::VecDeque;

pub struct Rule {
    pub level: u32,
    pub venom_rate: f64,
    pub guillotine_rate: f64,
    pub tick: f64,
    pub burst: f64,
    pub hit: f64,
    pub missing: f64,
    pub bonus: f64,
    pub travel: Ms,
    pub period: Ms,
    pub duration: Ms,
    pub cap: usize,
}

#[derive(Clone, Copy)]
pub struct Loadout {
    pub weapon: bool,
    pub accessory: bool,
    pub mitigation: f64,
    pub versatility: f64,
}
impl Loadout {
    pub fn start(self, seed: u64, trial: u64) -> State {
        State {
            gear: self,
            venom: Driver::new(seed, trial, 1291718),
            blade: Driver::new(seed, trial, 1291728),
            shots: Default::default(),
            expires: Default::default(),
            dot: RefreshedTicks::new(Refresh::Pandemic, Z.period, Z.duration)
                .expect("checked spell data"),
            counts: [0; 3],
        }
    }
}
struct Driver {
    timer: RealPpm,
    rng: Stream,
}
impl Driver {
    fn new(seed: u64, trial: u64, id: u64) -> Self {
        Self {
            timer: Default::default(),
            rng: Stream::new(seed ^ id, trial),
        }
    }
    fn roll(&mut self, now: Ms, rate: f64) -> Result<bool, Error> {
        self.timer.attempt(now, rate, 0, true, |p| self.rng.roll(p))
    }
}
pub struct State {
    gear: Loadout,
    venom: Driver,
    blade: Driver,
    shots: VecDeque<(Ms, f64)>,
    expires: VecDeque<Ms>,
    dot: RefreshedTicks,
    pub counts: [u32; 3],
}
impl State {
    pub fn next(&self) -> Ms {
        self.shots
            .front()
            .map_or(Ms::MAX, |s| s.0)
            .min(self.expires.front().copied().unwrap_or(Ms::MAX))
            .min(self.dot.next_tick().unwrap_or(Ms::MAX))
    }
    fn poison(&mut self, now: Ms) -> Result<(), Error> {
        self.counts[1] += 1;
        self.dot.apply(now)?;
        if self.expires.len() < Z.cap {
            self.expires.push_back(now + Z.duration + 1);
        }
        Ok(())
    }
    pub fn resolve(
        &mut self,
        now: Ms,
        mul: f64,
        mut emit: impl FnMut(u32, f64) -> Result<(), Error>,
    ) -> Result<bool, Error> {
        let mut hit = false;
        while self.expires.front() == Some(&now) {
            self.expires.pop_front();
            self.counts[2] += 1;
            emit(1306639, Z.burst * self.gear.versatility * mul)?;
            hit = true;
        }
        if let Some(weight) = self.dot.consume(now)? {
            if !self.expires.is_empty() {
                emit(
                    1306635,
                    Z.tick * self.gear.versatility * mul * weight * self.expires.len() as f64,
                )?;
            }
        }
        while self.shots.front().is_some_and(|s| s.0 == now) {
            let (_, amount) = self.shots.pop_front().unwrap();
            emit(if self.gear.weapon { 1306624 } else { 1306604 }, amount)?;
            if self.gear.weapon {
                self.poison(now)?;
            }
            hit = true;
        }
        Ok(hit)
    }
    pub fn attack(&mut self, now: Ms, haste: f64, hp: f64, mul: f64) -> Result<(), Error> {
        if self.gear.weapon && self.venom.roll(now, Z.venom_rate * haste)? {
            self.poison(now)?;
        }
        if self.gear.accessory && self.blade.roll(now, Z.guillotine_rate * haste)? {
            self.counts[0] += 1;
            let damage = Z.hit
                * self.gear.mitigation
                * self.gear.versatility
                * mul
                * (1. + Z.missing * (100. - hp))
                * if self.gear.weapon { Z.bonus } else { 1. };
            self.shots.push_back((now + Z.travel, damage));
        }
        Ok(())
    }
}
#[test]
fn staggered_applications_keep_tick_phase_and_burst_independently() {
    let mut s = Loadout {
        weapon: true,
        accessory: true,
        mitigation: 0.7,
        versatility: 1.,
    }
    .start(1, 1);
    s.shots.push_back((1300, 123.));
    let mut events = vec![];
    for t in [1300, 2300, 3300, 4300, 5300, 6300, 6358, 7300, 7301] {
        s.resolve(t, 1., |id, d| {
            events.push((id, d));
            Ok(())
        })
        .unwrap();
        if t == 6358 {
            s.poison(t).unwrap();
        }
    }
    assert_eq!(events[0], (1306624, 123.));
    assert_eq!(events[6], (1306635, Z.tick * 2.));
    assert_eq!(events[7], (1306639, Z.burst));
    assert_eq!(s.next(), 8300);
}
