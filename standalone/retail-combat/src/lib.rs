//! Shared timeline. Specializations own their event scheduling and state.
//! Times are absolute integer milliseconds. Every interval is half open.
pub type Ms = u64;
pub type Unit = u32;

#[derive(Clone, Debug)]
pub struct Phase {
    pub duration: Ms,
    /// Stable identities across phases. An empty list represents downtime.
    pub enemies: Vec<Unit>,
    pub moving: bool,
    pub in_melee: bool,
}

#[derive(Debug, PartialEq)]
pub enum Error {
    TrialCount,
    Unsupported,
    Unavailable,
    Empty,
    Duration,
    DuplicateTarget,
    NonAdvancing,
    InvalidAmount,
    InvalidTarget,
}

pub struct Encounter {
    phases: Vec<Phase>,
    duration: Ms,
}

pub struct Window<'a> {
    pub encounter_end: Ms,
    pub start: Ms,
    pub end: Ms,
    pub phase: &'a Phase,
}

impl Window<'_> {
    /// Fixed-time single boss with linear health loss across the entire fight.
    /// Other health models (e.g. independent adds) must supply their own curve.
    pub fn linear_boss_percent(&self, now: Ms) -> f64 {
        100. * self.encounter_end.saturating_sub(now) as f64 / self.encounter_end as f64
    }
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Kind {
    Damage,
    Healing,
    Absorb,
    DamageTaken,
}

#[derive(Clone, Copy, Debug)]
pub struct Event {
    pub source: Unit,
    pub target: Unit,
    pub spell: u32,
    pub kind: Kind,
    pub amount: f64,
}

pub trait Sink {
    fn record(&mut self, time: Ms, event: Event);
}

#[derive(Default)]
pub struct Damage {
    amount: f64,
}

impl Sink for Damage {
    fn record(&mut self, _: Ms, event: Event) {
        if event.kind == Kind::Damage {
            self.amount += event.amount;
        }
    }
}

pub struct Output<'a, S> {
    time: Ms,
    enemies: &'a [Unit],
    sink: &'a mut S,
}

impl<S: Sink> Output<'_, S> {
    pub fn emit(&mut self, event: Event) -> Result<(), Error> {
        if !event.amount.is_finite() || event.amount < 0. {
            return Err(Error::InvalidAmount);
        }
        if event.kind == Kind::Damage && !self.enemies.contains(&event.target) {
            return Err(Error::InvalidTarget);
        }
        self.sink.record(self.time, event);
        Ok(())
    }
}

/// A fresh or reset actor is required per run. Resolve simultaneous effects
/// together and return the next absolute wake-up or None to wait for a phase.
pub trait Actor {
    fn step<S: Sink>(
        &mut self,
        now: Ms,
        window: &Window<'_>,
        output: &mut Output<'_, S>,
    ) -> Result<Option<Ms>, Error>;
}

impl Encounter {
    pub fn new(phases: Vec<Phase>) -> Result<Self, Error> {
        if phases.is_empty() {
            return Err(Error::Empty);
        }
        let mut duration: Ms = 0;
        for p in &phases {
            if p.duration == 0 {
                return Err(Error::Duration);
            }
            duration = duration.checked_add(p.duration).ok_or(Error::Duration)?;
            for (i, id) in p.enemies.iter().enumerate() {
                if p.enemies[..i].contains(id) {
                    return Err(Error::DuplicateTarget);
                }
            }
        }
        Ok(Self { phases, duration })
    }
    pub fn duration(&self) -> Ms {
        self.duration
    }

    /// Phase changes always wake the actor, even during a cooldown. The actor
    /// keeps its timers and must recheck readiness on every wake-up.
    pub fn run<A: Actor, S: Sink>(&self, actor: &mut A, sink: &mut S) -> Result<(), Error> {
        let mut start = 0;
        for phase in &self.phases {
            let end = start + phase.duration;
            let window = Window {
                encounter_end: self.duration,
                start,
                end,
                phase,
            };
            let mut now = start;
            while now < end {
                let mut out = Output {
                    time: now,
                    enemies: &phase.enemies,
                    sink,
                };
                match actor.step(now, &window, &mut out)? {
                    Some(t) if t <= now => return Err(Error::NonAdvancing),
                    Some(t) => now = t,
                    None => break,
                }
            }
            start = end;
        }
        Ok(())
    }

    pub fn dps(&self, actor: &mut impl Actor) -> Result<f64, Error> {
        let mut damage = Damage::default();
        self.run(actor, &mut damage)?;
        let dps = damage.amount / (self.duration as f64 / 1000.);
        if dps.is_finite() {
            Ok(dps)
        } else {
            Err(Error::InvalidAmount)
        }
    }
}
pub mod area;
pub mod batch;
pub mod charges;
pub mod expression;
pub mod haste;
pub mod pending;
pub mod periodic;
pub mod prd;
pub mod rppm;
pub mod scenario;
pub mod stacks;
pub mod trials;
