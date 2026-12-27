//! Execute in the weapon-only Slayer control. sc_warrior.cpp:4484 and 1712.
use super::{spell, CombatStats, Cost, Ms, Part};
use crate::fury::Fury;
use retail_combat::{rppm::RealPpm, trials::Stream};

pub(super) struct Plan {
    pub hands: [Part; 2],
    threshold: f64,
    pub clock: Clock,
    minimum: f64,
    maximum: f64,
    pub gain: f64,
    wrath_duration: Ms,
    wrath_factor: f64,
    icd: Ms,
    lifetime: Ms,
    cap: u16,
}

#[derive(Clone, Copy)]
pub(super) struct Clock {
    cooldown: Ms,
    rate: f64,
}
impl Clock {
    /// Sudden Death and the base cooldown depend on talents, not on the
    /// individual haste combinations in the speed table.
    pub fn factory(build: &Fury) -> impl Fn(f64) -> Self {
        let sd = spell(29725).unwrap().real_ppm.unwrap();
        let base = if build.entry(112301).is_some() {
            sd.base
        } else {
            0.
        };
        let cd = spell(5308).unwrap().timing.cooldown_ms.unwrap() as f64 - build.raw(112279, 3);
        move |speed| Self {
            cooldown: (cd / speed) as Ms,
            rate: base * if sd.haste { speed } else { 1. },
        }
    }
}
impl Plan {
    pub fn prepare(stats: CombatStats, direct: f64, build: &Fury) -> Result<Self, crate::Error> {
        let execute = spell(5308).unwrap();
        let Cost::Range {
            kind: 1,
            minimum,
            maximum,
            ..
        } = execute.cost
        else {
            return Err(crate::Error::Entry);
        };
        let divisor = execute.effects[2].divisor;
        let base = minimum * (1. + build.raw(112300, 1) / 100.);
        let extra = maximum - minimum + build.raw(112300, 2) / divisor;
        let sd = spell(29725).unwrap();
        let buff = spell(52437).unwrap();
        let (wrath_duration, wrath_factor) = if let Some(talent) = build.entry(136453) {
            let id = talent
                .effects()
                .find(|e| e.effect.index == 2)
                .ok_or(crate::Error::Entry)?
                .effect
                .trigger;
            let aura = spell(id).ok_or(crate::Error::Entry)?;
            let factor = crate::shared_modifier(&[184707, 184709, 201364, 201363], |child| {
                aura.effects().find_map(|e| e.amount_factor(child, false))
            })?;
            (super::super::duration(id), factor)
        } else {
            (0, 1.)
        };
        Ok(Self {
            hands: std::array::from_fn(|i| {
                Part::prepare(&execute.effects[i], i == 1, stats, direct)
            }),
            threshold: if build.entry(112279).is_some() {
                build.raw(112279, 2)
            } else {
                20.
            },
            clock: Clock::factory(build)(1. + stats.haste),
            minimum: base,
            maximum: base + extra,
            wrath_duration,
            wrath_factor,
            gain: (execute.effects[2].value + build.raw(112300, 3) + build.raw(136453, 1))
                / divisor,
            icd: sd.timing.internal_ms.unwrap(),
            lifetime: super::super::duration(buff.id),
            cap: buff.max_stacks.unwrap(),
        })
    }
}

#[derive(Default)]
pub struct State {
    timer: RealPpm,
    wrath_until: Ms,
    pub(super) ready: Ms,
    stacks: u16,
    expires: Ms,
    pub casts: usize,
    pub spent: f64,
    pub procs: usize,
    pub uptime_ms: Ms,
}

impl State {
    pub(super) fn rampage_factor(&self, p: &Plan, now: Ms) -> f64 {
        if now < self.wrath_until {
            p.wrath_factor
        } else {
            1.
        }
    }
    pub(super) fn up(&self, now: Ms) -> bool {
        self.stacks != 0 && now < self.expires
    }
    pub(super) fn eligible(&self, p: &Plan, now: Ms, health: f64, rage: f64) -> bool {
        (self.up(now) || health <= p.threshold) && rage >= p.minimum && self.ready <= now + 250
    }
    pub(super) fn cast(&mut self, p: &Plan, clock: Clock, now: Ms, rage: &mut f64) -> f64 {
        let cost = rage.min(p.maximum);
        *rage -= cost;
        self.spent += cost;
        self.casts += 1;
        self.wrath_until = now + p.wrath_duration;
        self.ready = now + clock.cooldown;
        cost
    }
    pub(super) fn trigger(&mut self, p: &Plan, now: Ms) {
        self.procs += 1;
        self.ready = now;
        if self.expires <= now {
            self.stacks = 0;
        }
        self.stacks = (self.stacks + 1).min(p.cap);
        self.expires = now + p.lifetime;
    }

    pub(super) fn special(
        &mut self,
        p: &Plan,
        clock: Clock,
        now: Ms,
        rng: &mut Stream,
    ) -> Result<(), retail_combat::Error> {
        if self
            .timer
            .attempt(now, clock.rate, p.icd, true, |chance| rng.roll(chance))?
        {
            self.trigger(p, now);
        }
        Ok(())
    }

    // Both the parent's RPPM roll and the main hand's Slayer strike
    // are resolved before Execute consumes Sudden Death.
    pub(super) fn consume(&mut self, now: Ms) -> bool {
        if !self.up(now) {
            return false;
        }
        self.stacks -= 1;
        true
    }
    pub(super) fn finish(&mut self, now: Ms, end: Ms) {
        if self.up(now) {
            self.uptime_ms += end.min(self.expires) - now;
        }
    }
}

#[test]
fn thresholds_and_dynamic_cost() {
    let stats = CombatStats::probe();
    let base = Plan::prepare(stats, 0.7, &Fury::new(&[]).unwrap()).unwrap();
    let mut state = State::default();
    assert!(!state.eligible(&base, 0, 20.01, 100.));
    assert!(!state.eligible(&base, 0, 20., 19.99));
    assert!(state.eligible(&base, 0, 20., 20.));
    let mut rage = 27.95;
    state.cast(&base, base.clock, 0, &mut rage);
    assert_eq!((rage, state.spent, state.ready), (0., 27.95, 5955));
    let mass = Plan::prepare(stats, 0.7, &Fury::new(&[(112279, 1), (112300, 1)]).unwrap()).unwrap();
    assert!(!state.eligible(&mass, 6000, 35.01, 0.));
    assert!(state.eligible(&mass, 6000, 35., 0.));
    assert_eq!(
        (mass.maximum, mass.gain, mass.clock.cooldown),
        (0., 20., 4466)
    );
    state.stacks = 1;
    state.expires = 8000;
    assert!(state.eligible(&mass, 7999, 100., 0.));
    assert!(!state.eligible(&mass, 8000, 100., 0.));
}
