//! Live 85739. Consume one stack after an entire foreground attack,
//! including both hands or the last delayed Rampage impact.
use super::{attack, bleeds, Action, CombatStats, RagePlan, Weapon, SLAYER_INPUTS};
use crate::{apl::Policy, fury::Fury, spell, Lifetime, Op, Stats, Value};
use retail_combat::{periodic::ExtendedTicks, Error, Event, Kind, Ms, Output, Sink, Unit};

pub(super) struct Rules {
    pub policy: Policy<Action>,
    pub improved: bool,
    pub cadence: f64,
    duration: Ms,
    stacks: u16,
    extra: usize,
    fraction: f64,
}

impl Rules {
    fn prepare(build: &Fury) -> Result<Self, crate::Error> {
        let aura = spell(85739).ok_or(crate::Error::Entry)?;
        let Some(Lifetime::Finite(duration)) = aura.timing.duration else {
            return Err(crate::Error::Entry);
        };
        let mut effects = aura.effects();
        let Value::Number(Op::Flat, extra) = effects
            .next()
            .ok_or(crate::Error::Entry)?
            .evaluate(Stats::default())?
        else {
            return Err(crate::Error::Entry);
        };
        let Value::Number(Op::Fraction, fraction) = effects
            .next()
            .ok_or(crate::Error::Entry)?
            .evaluate(Stats::default())?
        else {
            return Err(crate::Error::Entry);
        };
        let policy = Policy::prepare(
            72,
            "slayer_aoe",
            |_, key| match key {
                "talent.improved_whirlwind" => Some(9),
                "buff.whirlwind.stack" => Some(10),
                _ => SLAYER_INPUTS.iter().position(|&s| s == key),
            },
            |name, opts| {
                if !opts.is_empty() {
                    None
                } else {
                    match name {
                        "whirlwind" => Some(Action::Whirlwind),
                        "avatar" | "bladestorm" | "execute" | "odyns_fury" | "storm_bolt" => {
                            Some(Action::Omitted)
                        }
                        _ => attack(name),
                    }
                }
            },
        )
        .map_err(|_| crate::Error::Entry)?;
        Ok(Self {
            policy,
            cadence: 1.,
            improved: build.entry(112298).is_some(),
            duration,
            stacks: aura.max_stacks.ok_or(crate::Error::Entry)?,
            extra: extra as usize,
            fraction,
        })
    }
}

impl RagePlan {
    /// Weapon-only Slayer control. The equipped rotation additionally
    /// requires area handling for hero attacks, items, and other bleeds.
    pub fn cleave_control(
        stats: CombatStats,
        ap: f64,
        weapons: [Weapon; 2],
        entries: &[(u32, u8)],
    ) -> Result<Self, crate::Error> {
        if entries.iter().any(|&(id, _)| {
            !matches!(
                id,
                137472 | 112298 | 136452 | 137487 | 112259 | 112255 | 112276
            )
        }) {
            return Err(crate::Error::Entry);
        }
        let mut ranks = entries.to_vec();
        ranks.extend(super::super::CONTROL_RANKS);
        let build = Fury(crate::select_build(72, &ranks)?);
        let mut plan = Self::from_build(stats, ap, weapons, &build)?.slayer_control(true)?;
        plan.bleeds = bleeds::Plan::prepare(&build, stats)?;
        let mut rules = Rules::prepare(&build)?;
        rules.cadence = (1. + stats.haste).recip();
        plan.cleave = Some(rules);
        Ok(plan)
    }
}

#[derive(Default)]
pub(super) struct State {
    end: Ms,
    remaining: u16,
    rends: Vec<(Unit, bleeds::State)>,
    dots: Vec<(Unit, ExtendedTicks)>,
}

impl State {
    pub fn stacks(&self, now: Ms) -> u16 {
        if now < self.end {
            self.remaining
        } else {
            0
        }
    }
    pub fn refill(&mut self, rule: &Rules, now: Ms) {
        if rule.improved {
            self.remaining = rule.stacks;
            self.end = now + rule.duration;
        }
    }
    pub fn consume(&mut self, now: Ms) {
        self.remaining = self.stacks(now).saturating_sub(1);
    }
    pub fn copies<'a>(&self, rule: &Rules, now: Ms, targets: &'a [Unit]) -> (&'a [Unit], f64) {
        if self.stacks(now) == 0 {
            return (&[], 0.);
        }
        (
            &targets[1..targets.len().min(rule.extra + 1)],
            rule.fraction,
        )
    }
    pub fn apply(
        &mut self,
        now: Ms,
        targets: &[Unit],
        template: &ExtendedTicks,
    ) -> Result<(), Error> {
        for &target in targets {
            if let Some((_, dot)) = self.dots.iter_mut().find(|(t, _)| *t == target) {
                dot.apply(now)?;
            } else {
                let mut dot = template.clone();
                dot.apply(now)?;
                self.dots.push((target, dot));
            }
        }
        Ok(())
    }
    pub fn rend(
        &mut self,
        plan: &bleeds::Plan,
        now: Ms,
        cadence: f64,
        targets: &[Unit],
    ) -> Result<(), Error> {
        for &target in targets {
            if let Some((_, state)) = self.rends.iter_mut().find(|(t, _)| *t == target) {
                state.rend(plan, now, cadence)?;
            } else {
                let mut state = plan.start();
                state.rend(plan, now, cadence)?;
                self.rends.push((target, state));
            }
        }
        Ok(())
    }
    pub fn tick<S: Sink>(
        &mut self,
        now: Ms,
        targets: &[Unit],
        amount: f64,
        plan: &bleeds::Plan,
        active: f64,
        crit: f64,
        cadence: f64,
        out: &mut Output<'_, S>,
    ) -> Result<(), Error> {
        self.rends.retain(|(id, _)| targets.contains(id));
        for (target, state) in &mut self.rends {
            if state.next() == now {
                state.tick(plan, now, active, crit, cadence, &mut |spell, amount| {
                    out.emit(Event {
                        source: 0,
                        target: *target,
                        spell,
                        kind: Kind::Damage,
                        amount,
                    })
                })?;
            }
        }
        self.rends.retain(|(_, state)| state.next() != Ms::MAX);
        self.dots.retain(|(id, _)| targets.contains(id));
        for (target, dot) in &mut self.dots {
            if dot.consume(now)? {
                out.emit(Event {
                    source: 0,
                    target: *target,
                    spell: 113344,
                    kind: Kind::Damage,
                    amount,
                })?;
            }
        }
        self.dots.retain(|(_, dot)| dot.next_tick().is_some());
        Ok(())
    }
    pub fn next(&self) -> Ms {
        self.dots
            .iter()
            .filter_map(|(_, dot)| dot.next_tick())
            .chain(self.rends.iter().map(|(_, state)| state.next()))
            .min()
            .unwrap_or(Ms::MAX)
    }
}

#[test]
fn refresh_spend_and_expire_whirlwind() {
    let plain = Rules::prepare(&Fury::new(&[]).unwrap()).unwrap();
    let r = Rules::prepare(&Fury::new(&[(112298, 1)]).unwrap()).unwrap();
    let mut s = State::default();
    let enemies = [1, 2, 3, 4, 5, 6];
    s.refill(&plain, 0);
    assert_eq!(s.stacks(0), 0);
    s.refill(&r, 100);
    assert_eq!(s.copies(&r, 100, &enemies), (&enemies[1..5], 0.65));
    for left in (0..4).rev() {
        s.consume(200);
        assert_eq!(s.stacks(200), left);
    }
    assert!(s.copies(&r, 200, &enemies).0.is_empty());
    s.refill(&r, 500);
    s.consume(600);
    s.refill(&r, 1000);
    assert_eq!(s.stacks(20999), 4);
    assert_eq!(s.stacks(21000), 0);
}
