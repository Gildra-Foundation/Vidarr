//! Live 85739. Consume one stack after an entire foreground attack,
//! including both hands or the last delayed Rampage impact.
use super::{attack, bleeds, slayer, Action, CombatStats, RagePlan, Weapon, SLAYER_INPUTS};
use crate::{apl::Policy, fury::Fury, spell, Lifetime, Op, Stats, Value};
use retail_combat::{periodic::ExtendedTicks, Error, Event, Kind, Ms, Output, Sink, Unit};
use std::num::NonZeroUsize;

pub(super) struct Rules {
    pub policy: Policy<Action>,
    pub improved: bool,
    pub cadence: f64,
    pub reap: retail_combat::area::Area,
    duration: Ms,
    stacks: u16,
    extra: usize,
    fraction: f64,
}

impl Rules {
    pub(super) fn prepare(build: &Fury, execute: bool) -> Result<Self, crate::Error> {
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
                        "bladestorm" if build.entry(112284).is_some() => Some(Action::Blade),
                        "storm_bolt" if build.entry(112198).is_some() => Some(Action::Bolt),
                        "odyns_fury" if build.entry(136735).is_some() => Some(Action::Odyn),
                        "execute" if execute => Some(Action::Execute),
                        "avatar" | "bladestorm" | "execute" | "odyns_fury" | "storm_bolt" => {
                            Some(Action::Omitted)
                        }
                        _ => attack(name),
                    }
                }
            },
        )
        .map_err(|_| crate::Error::Entry)?;
        if extra != 4. {
            return Err(crate::Error::Entry);
        }
        Ok(Self {
            reap: retail_combat::area::Area {
                soft_cap: NonZeroUsize::new(build.raw(117406, 1) as usize),
                full_targets: 0,
                split: false,
                max_enemies: NonZeroUsize::new(20).unwrap(),
            },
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
        Self::area_control(stats, ap, weapons, entries, false)
    }

    pub fn cleave_execute_control(
        stats: CombatStats,
        ap: f64,
        weapons: [Weapon; 2],
        entries: &[(u32, u8)],
    ) -> Result<Self, crate::Error> {
        Self::area_control(stats, ap, weapons, entries, true)
    }

    fn area_control(
        stats: CombatStats,
        ap: f64,
        weapons: [Weapon; 2],
        entries: &[(u32, u8)],
        execute: bool,
    ) -> Result<Self, crate::Error> {
        if entries.iter().any(|&(id, _)| {
            !(execute
                && matches!(
                    id,
                    112300
                        | 112279
                        | 112301
                        | 136451
                        | 117411
                        | 117381
                        | 117385
                        | 117406
                        | 117407
                        | 117417
                        | 112284
                        | 112198
                        | 117383
                        | 136074
                        | 136735
                ))
                && !matches!(
                    id,
                    137472 | 112298 | 136452 | 137487 | 112259 | 112255 | 112276
                )
        }) {
            return Err(crate::Error::Entry);
        }
        let mut ranks = entries.to_vec();
        ranks.extend(super::super::CONTROL_RANKS);
        let build = Fury(crate::select_build(72, &ranks)?);
        if entries.iter().any(|&(id, _)| {
            matches!(
                id,
                117381 | 117385 | 117406 | 117407 | 117417 | 117383 | 136074
            )
        }) && build.entry(117411).is_none()
        {
            return Err(crate::Error::Entry);
        }
        let mut plan = if execute {
            Self::with_execute(stats, ap, weapons, &build)?
        } else {
            let mut base = Self::from_build(stats, ap, weapons, &build)?.slayer_control(true)?;
            base.bleeds = bleeds::Plan::prepare(&build, stats)?;
            base
        };
        let mut rules = Rules::prepare(&build, execute)?;
        rules.cadence = (1. + stats.haste).recip();
        plan.cleave = Some(rules);
        Ok(plan)
    }
}

pub(super) enum Wound {
    Rend(f64),
    Deep,
}

#[derive(Default)]
pub(super) struct State {
    end: Ms,
    remaining: u16,
    debuffs: Vec<(Unit, slayer::Overwhelmed)>,
    due: Option<Ms>,
    wounds: Vec<(Unit, bleeds::State)>,
    dots: Vec<(Unit, ExtendedTicks)>,
}

fn multiplier(
    entries: &[(Unit, slayer::Overwhelmed)],
    hero: Option<&slayer::Plan>,
    target: Unit,
    now: Ms,
) -> f64 {
    hero.and_then(|plan| {
        entries
            .iter()
            .find(|(id, _)| *id == target)
            .map(|(_, d)| d.target(plan, now))
    })
    .unwrap_or(1.)
}

impl State {
    pub fn secondary(&self, hero: Option<&slayer::Plan>, target: Unit, now: Ms) -> f64 {
        multiplier(&self.debuffs, hero, target, now)
    }
    pub fn debuff(&mut self, target: Unit) -> &mut slayer::Overwhelmed {
        if let Some(i) = self.debuffs.iter().position(|(id, _)| *id == target) {
            &mut self.debuffs[i].1
        } else {
            self.debuffs.push((target, slayer::Overwhelmed::default()));
            &mut self.debuffs.last_mut().unwrap().1
        }
    }
    pub fn reap<S: Sink>(
        &mut self,
        hero: &slayer::Plan,
        now: Ms,
        targets: &[Unit],
        amount: f64,
        out: &mut Output<'_, S>,
    ) -> Result<(), Error> {
        for &target in targets {
            let state = self.debuff(target);
            out.emit(Event {
                source: 0,
                target,
                kind: Kind::Damage,
                spell: 446005,
                amount: amount * state.target(hero, now),
            })?;
            state.after_hit(hero, now);
        }
        Ok(())
    }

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
        if !targets.is_empty() {
            self.reschedule();
        }
        Ok(())
    }
    pub fn apply_wound(
        &mut self,
        plan: &bleeds::Plan,
        now: Ms,
        effect: Wound,
        targets: &[Unit],
    ) -> Result<(), Error> {
        for &target in targets {
            let state = if let Some((_, state)) = self.wounds.iter_mut().find(|(t, _)| *t == target)
            {
                state
            } else {
                self.wounds.push((target, plan.start()));
                &mut self.wounds.last_mut().unwrap().1
            };
            match effect {
                Wound::Rend(cadence) => state.rend(plan, now, cadence)?,
                Wound::Deep => state.execute(now)?,
            }
        }
        if !targets.is_empty() {
            self.reschedule();
        }
        Ok(())
    }
    // Encounter::run starts every phase at its boundary. Enemy membership
    // stays fixed until the next boundary, including between bleed ticks.
    pub fn enter_phase(&mut self, targets: &[Unit]) {
        self.debuffs.retain(|(id, _)| targets.contains(id));
        self.wounds.retain(|(id, _)| targets.contains(id));
        self.dots.retain(|(id, _)| targets.contains(id));
        self.reschedule();
    }
    pub fn tick<S: Sink>(
        &mut self,
        now: Ms,
        amount: f64,
        bleed_scale: f64,
        plan: &bleeds::Plan,
        hero: Option<&slayer::Plan>,
        active: f64,
        crit: f64,
        cadence: f64,
        out: &mut Output<'_, S>,
    ) -> Result<(), Error> {
        if self.due != Some(now) {
            return Ok(());
        }
        for (target, state) in &mut self.wounds {
            if state.next() == now {
                state.tick(plan, now, active, crit, cadence, &mut |spell, amount| {
                    out.emit(Event {
                        source: 0,
                        target: *target,
                        spell,
                        kind: Kind::Damage,
                        amount: amount
                            * bleed_scale
                            * multiplier(&self.debuffs, hero, *target, now),
                    })
                })?;
            }
        }
        self.wounds.retain(|(_, state)| state.next() != Ms::MAX);
        for (target, dot) in &mut self.dots {
            if dot.consume(now)? {
                out.emit(Event {
                    source: 0,
                    target: *target,
                    spell: 113344,
                    kind: Kind::Damage,
                    amount: amount * bleed_scale * multiplier(&self.debuffs, hero, *target, now),
                })?;
            }
        }
        self.dots.retain(|(_, dot)| dot.next_tick().is_some());
        self.reschedule();
        Ok(())
    }
    fn reschedule(&mut self) {
        self.due = self
            .dots
            .iter()
            .filter_map(|(_, dot)| dot.next_tick())
            .chain(self.wounds.iter().map(|(_, state)| state.next()))
            .min()
            .filter(|&t| t != Ms::MAX);
    }
    pub fn next(&self) -> Ms {
        self.due.unwrap_or(Ms::MAX)
    }
}

#[test]
fn refresh_spend_and_expire_whirlwind() {
    let plain = Rules::prepare(&Fury::new(&[]).unwrap(), false).unwrap();
    let r = Rules::prepare(&Fury::new(&[(112298, 1)]).unwrap(), false).unwrap();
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

#[test]
fn phase_change_drops_departed_bleeds_and_preserves_survivors() {
    let mut state = State::default();
    let template = ExtendedTicks::new(1000, 4000).unwrap();
    state.apply(0, &[2], &template).unwrap();
    state.apply(500, &[3], &template).unwrap();
    assert_eq!(state.next(), 1000);
    state.enter_phase(&[1, 3, 4]);
    assert_eq!(state.next(), 1500);
    state.enter_phase(&[1, 2]);
    assert_eq!(state.next(), Ms::MAX);
}
