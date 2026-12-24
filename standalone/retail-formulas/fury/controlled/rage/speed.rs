//! Prepared haste combinations. Table index is the stack count plus
//! offsets for each selected binary aura. No spell lookups during combat.
use super::{execute, spell, CombatStats, Fighter, Ms, Weapon};
use retail_combat::{
    haste::Change,
    stacks::{StackRule, TimedStacks},
    Error,
};

pub(super) struct Clock {
    multiplier: f64,
    pub swings: [Ms; 2],
    pub accelerated: [Ms; 2],
    pub gcd: Ms,
    bt: Ms,
    rb: Ms,
    pub execute: execute::Clock,
}
pub(super) struct Surge {
    pub duration: Ms,
    pub damage: f64,
    speed: f64,
}
pub(super) struct Plan {
    pub duration: Option<Ms>,
    pub surge: Option<Surge>,
    pub frenzy: Option<StackRule>,
    enrage_offset: usize,
    euphoria_offset: usize,
    pub clocks: Vec<Clock>,
}

impl Plan {
    pub fn prepare(
        stats: CombatStats,
        weapons: [Weapon; 2],
        build: &crate::fury::Fury,
    ) -> Result<Self, crate::Error> {
        let has = |id| build.entry(id).is_some();
        let duration = has(136076).then(|| super::super::duration(1270731));
        let surge = has(136449).then(|| Surge {
            duration: super::super::duration(1265560),
            damage: 1. + super::super::super::raw(1265560, 2) / 100.,
            speed: 1. + super::super::super::raw(1265560, 1) / 100.,
        });
        let cap = if has(112275) {
            spell(335082)
                .and_then(|s| s.max_stacks)
                .ok_or(crate::Error::Entry)?
        } else {
            0
        };
        let frenzy = if cap > 0 {
            Some(
                StackRule::new(cap, super::super::duration(335082))
                    .map_err(|_| crate::Error::Entry)?,
            )
        } else {
            None
        };
        let stacks = usize::from(cap) + 1;
        let enrage_offset = if has(112267) { stacks } else { 0 };
        let euphoria_offset = if duration.is_some() {
            stacks + enrage_offset
        } else {
            0
        };
        let mut clocks = Vec::new();
        let bt = spell(23881).unwrap().timing;
        let rb = spell(85288).unwrap().timing;
        let per_stack = build.raw(112275, 1) / 100.;
        let factor = |id| 1. + super::super::super::raw(id, 1) / 100.;
        for eup in 0..=usize::from(duration.is_some()) {
            for enr in 0..=usize::from(has(112267)) {
                for count in 0..stacks {
                    let rate = (1. + stats.haste)
                        * (1. + per_stack * count as f64)
                        * if enr == 1 { factor(184362) } else { 1. }
                        * if eup == 1 { factor(1270731) } else { 1. };
                    let interval = |ms: Ms| (ms as f64 / rate) as Ms;
                    clocks.push(Clock {
                        multiplier: rate.recip(),
                        accelerated: weapons.map(|w| {
                            (w.speed_ms as f64 / (rate * surge.as_ref().map_or(1., |s| s.speed)))
                                as Ms
                        }),
                        swings: weapons.map(|w| interval(w.speed_ms)),
                        gcd: interval(bt.gcd_ms.unwrap()).max(750),
                        bt: interval(bt.cooldown_ms.unwrap()),
                        rb: interval(rb.charges.unwrap().recharge_ms),
                        execute: execute::Clock::prepare(rate, build),
                    });
                }
            }
        }
        Ok(Self {
            duration,
            surge,
            frenzy,
            enrage_offset,
            euphoria_offset,
            clocks,
        })
    }
}
pub(super) struct State {
    pub frenzy: Option<TimedStacks>,
    pub index: usize,
    pub enrage_end: Ms,
    pub euphoria_end: Ms,
    pub surge_end: Ms,
    pub surge_active: bool,
}
impl State {
    pub fn new(plan: Option<&Plan>) -> Self {
        Self {
            frenzy: plan.and_then(|p| p.frenzy).map(StackRule::start),
            index: 0,
            enrage_end: Ms::MAX,
            euphoria_end: Ms::MAX,
            surge_end: Ms::MAX,
            surge_active: false,
        }
    }
    pub fn next(&self) -> Ms {
        self.enrage_end
            .min(self.euphoria_end)
            .min(self.surge_end)
            .min(
                self.frenzy
                    .as_ref()
                    .and_then(TimedStacks::next_event)
                    .unwrap_or(Ms::MAX),
            )
    }
}
fn swing_at(delta: Change, now: Ms, due: Ms) -> Result<Ms, Error> {
    // At expiration a swing can already be due on this event. Keep it
    // in the current pass. A shortened future swing needs a new event.
    if due <= now {
        return Ok(due);
    }
    Ok(delta.swing(now, due)?.max(now + 1))
}

#[test]
fn expiration_does_not_postpone_a_due_swing() {
    let slow = Change::new(1. / 1.15, 1.).unwrap();
    let fast = Change::new(1., 1. / 1.15).unwrap();
    assert_eq!(swing_at(slow, 11972, 11972), Ok(11972));
    assert_eq!(swing_at(fast, 3972, 3973), Ok(3973));
}

impl Fighter<'_> {
    pub(super) fn observe_enrage(&mut self, now: Ms) -> Result<(), Error> {
        if self
            .plan
            .speed
            .as_ref()
            .is_some_and(|p| p.enrage_offset > 0)
        {
            // The chosen expiry changes future event times, so an average
            // buff uptime cannot represent both branches of the rotation.
            let end = super::observe_expiry(&mut self.rotation, &mut self.rng);
            self.speed.enrage_end = if end > now { end } else { Ms::MAX };
            self.update_speed(now)?;
        }
        Ok(())
    }
    pub(super) fn update_speed(&mut self, now: Ms) -> Result<(), Error> {
        let p = self.plan;
        let plan = p.speed.as_ref().unwrap();
        let state = &mut self.speed;
        if state.enrage_end <= now {
            state.enrage_end = Ms::MAX;
        }
        if state.euphoria_end <= now {
            state.euphoria_end = Ms::MAX;
        }
        let count = match &mut state.frenzy {
            Some(f) => usize::from(f.advance(now)?),
            None => 0,
        };
        let index = count
            + plan.enrage_offset * usize::from(state.enrage_end != Ms::MAX)
            + plan.euphoria_offset * usize::from(state.euphoria_end != Ms::MAX);
        if state.surge_end <= now {
            state.surge_end = Ms::MAX;
        }
        let surge = state.surge_end != Ms::MAX;
        if index == state.index && surge == state.surge_active {
            return Ok(());
        }
        let clock = &plan.clocks[index];
        let old = plan.clocks[state.index].multiplier;
        let attack_rate = |active| {
            if active {
                plan.surge.as_ref().unwrap().speed
            } else {
                1.
            }
        };
        let swings = Change::new(
            old / attack_rate(state.surge_active),
            clock.multiplier / attack_rate(surge),
        )?;
        for swing in &mut self.swings {
            *swing = swing_at(swings, now, *swing)?;
        }
        state.index = index;
        state.surge_active = surge;
        if old == clock.multiplier {
            return Ok(());
        }
        let delta = Change::new(old, clock.multiplier)?;
        if let Some(storm) = &p.storm {
            self.storm.haste(storm, clock.multiplier)?;
        }
        let r = &mut self.rotation;
        r.bt = delta.cooldown(now, r.bt)?;
        r.bt_interval = clock.bt;
        r.rb.retime(delta, clock.rb)?;
        // SimC uses the actual recharge event directly on reschedule.
        r.rb_guard = false;
        self.execute.ready = delta.cooldown(now, self.execute.ready)?;
        // A queued action is waiting on its own cooldown, not the GCD.
        if let Some(action) = self.queued {
            r.gcd = match action {
                super::Action::Strike(super::StrikeFamily::Bloodthirst, _) => r.bt.max(now),
                super::Action::Strike(super::StrikeFamily::RagingBlow, _) => r.rb_ready().max(now),
                super::Action::Execute => self.execute.ready.max(now),
                _ => r.gcd,
            };
        }
        Ok(())
    }
}
