//! Slayer actor state and per-enemy Overwhelmed timers.
use super::{spell, CombatStats, Ms, Part};
use crate::fury::Fury;
use retail_combat::{
    prd::{Attempts, LinearProc},
    stacks::{StackRule, TimedStacks},
    trials::Stream,
};

pub(super) struct Plan {
    strike: Part,
    proc: LinearProc,
    executioner: StackRule,
    execution_bonus: f64,
    crit_chance: f64,
    critical: crate::critical::CriticalDamage,
    crit_bonus: f64,
    cruel: f64,
    blades: bool,
    threshold: u16,
    duration: Ms,
    cap: u16,
    reap: Option<Part>,
    reap_icd: Ms,
    reap_chance: f64,
    rampage_min: usize,
    rampage_chance: f64,
    reduction: Ms,
    per_stack: u16,
    debuff_duration: Ms,
    debuff_cap: u16,
    debuff_bonus: f64,
}

impl Plan {
    pub fn prepare(
        build: &Fury,
        stats: CombatStats,
        direct: f64,
    ) -> Result<Option<Self>, crate::Error> {
        if build.entry(117411).is_none() {
            return Ok(None);
        }
        let proc = spell(444767).unwrap();
        let execution = spell(445584).unwrap();
        let debuff = spell(445836).unwrap();
        let mercy = build.entry(117381).is_some();
        let demise = spell(445606).unwrap();
        let threshold = if build.entry(112301).is_some() {
            build.raw(117385, 1) as u16
        } else {
            0
        };
        Ok(Some(Self {
            crit_chance: if mercy {
                execution.effects[1].value / 100.
            } else {
                0.
            },
            cruel: 1. + build.raw(112248, 2) / 100.,
            critical: stats.critical,
            crit_bonus: if mercy {
                execution.effects[2].value / 100.
            } else {
                0.
            },
            blades: build.entry(117407).is_some(),
            threshold,
            duration: super::super::duration(demise.id),
            cap: demise.max_stacks.unwrap(),
            reap: ((threshold > 0 || build.entry(112298).is_some())
                && build.entry(117406).is_some())
            .then(|| Part::direct(446005, false, stats, direct)),
            rampage_min: build.raw(117406, 2) as usize,
            rampage_chance: build.raw(117406, 4) / 100.,
            reap_icd: spell(444775).unwrap().timing.internal_ms.unwrap(),
            reap_chance: build.raw(117385, 2) / 100.,
            strike: Part::direct(445579, false, stats, direct),
            proc: LinearProc::new(
                build.raw(117411, 1) / 100.,
                proc.timing.internal_ms.unwrap(),
            )
            .map_err(|_| crate::Error::Entry)?,
            executioner: StackRule::new(
                execution.max_stacks.ok_or(crate::Error::Entry)?,
                // Deadly Focus is applied by the label-based passive parser
                // (5931, spell 445584), even though the class declares it NYI.
                super::super::duration(execution.id) + build.raw(136075, 1) as Ms,
            )
            .map_err(|_| crate::Error::Entry)?,
            execution_bonus: execution.effects[0].value / 100.,
            reduction: (1000. * build.raw(117417, 1)) as Ms,
            per_stack: build.raw(117417, 2) as u16,
            debuff_duration: super::super::duration(debuff.id),
            debuff_cap: debuff.max_stacks.unwrap(),
            debuff_bonus: debuff.effects[0].value / 100.,
        }))
    }
}

#[derive(Default)]
pub(super) struct State {
    attempts: Attempts,
    executioner: Option<TimedStacks>,
    strikes: u16,
    imminent: u16,
    expires: Ms,
    pub imminent_ms: Ms,
    reap_ready: Ms,
    enemy: Overwhelmed,
}

#[derive(Default)]
pub(super) struct Overwhelmed {
    debuff: u16,
    until: Ms,
}

impl Overwhelmed {
    pub fn target(&self, plan: &Plan, now: Ms) -> f64 {
        if now < self.until {
            1. + plan.debuff_bonus * f64::from(self.debuff)
        } else {
            1.
        }
    }
    fn overwhelm(&mut self, plan: &Plan, now: Ms, amount: u16) {
        if now >= self.until {
            self.debuff = 0;
        }
        self.debuff = (self.debuff + amount).min(plan.debuff_cap);
        self.until = now + plan.debuff_duration;
    }
    pub fn after_hit(&mut self, plan: &Plan, now: Ms) {
        if plan.blades {
            self.overwhelm(plan, now, 1);
        }
    }
}

impl State {
    pub fn advance(&mut self, time: Ms) -> Result<(), retail_combat::Error> {
        if let Some(stacks) = &mut self.executioner {
            stacks.advance(time)?;
        }
        Ok(())
    }
    pub fn uptime(&self) -> Ms {
        self.executioner.as_ref().map_or(0, TimedStacks::uptime)
    }
    fn stacks(&self) -> u16 {
        self.executioner.as_ref().map_or(0, TimedStacks::active)
    }
    pub fn target(&self, plan: &Plan, now: Ms) -> f64 {
        self.enemy.target(plan, now)
    }
    pub fn after_hit(&mut self, plan: &Plan, now: Ms) {
        self.enemy.after_hit(plan, now);
    }
    pub fn execute_factors(&self, plan: &Plan, crit: f64) -> (f64, f64) {
        let n = f64::from(self.stacks());
        let chance = (crit + n * plan.crit_chance).min(1.);
        (
            1. + chance * plan.critical.bonus() * (1. + n * plan.crit_bonus) * plan.cruel,
            1. + n * plan.execution_bonus,
        )
    }
    pub fn extra(&self, now: Ms) -> u16 {
        if now < self.expires {
            self.imminent
        } else {
            0
        }
    }
    pub fn end_storm(&mut self) {
        self.imminent = 0;
    }
    pub fn finish(&mut self, now: Ms, end: Ms) {
        if self.imminent > 0 {
            self.imminent_ms += end.min(self.expires).saturating_sub(now);
        }
    }
    pub fn on_rampage(
        &mut self,
        plan: &Plan,
        now: Ms,
        hits: usize,
        rng: &mut Stream,
    ) -> Option<f64> {
        if hits < plan.rampage_min {
            return None;
        }
        self.try_reap(plan, now, plan.rampage_chance, rng)
    }

    // Both triggers share one internal cooldown. The caller snapshots the
    // target multiplier before this impact adds a stack of Overwhelmed.
    fn try_reap(&mut self, plan: &Plan, now: Ms, chance: f64, rng: &mut Stream) -> Option<f64> {
        let reap = plan.reap.as_ref()?;
        if now < self.reap_ready || (chance < 1. && !rng.roll(chance)) {
            return None;
        }
        self.reap_ready = now + plan.reap_icd;
        self.after_hit(plan, now);
        Some(reap.base)
    }
    pub fn on_sudden_execute(
        &mut self,
        plan: &Plan,
        now: Ms,
        ready: &mut Ms,
        rng: &mut Stream,
    ) -> Option<f64> {
        let mut hit = None;
        if plan.threshold > 0 {
            self.imminent = (self.extra(now) + 1).min(plan.cap);
            self.expires = now + plan.duration;
            hit = self.try_reap(plan, now, plan.reap_chance, rng);
        }
        let stacks = self.stacks();
        if stacks > 0 && plan.per_stack > 0 {
            *ready = ready.saturating_sub(plan.reduction * u64::from(stacks));
            self.enemy.overwhelm(plan, now, plan.per_stack * stacks);
        }
        hit
    }
    pub fn attempt(
        &mut self,
        plan: &Plan,
        now: Ms,
        rng: &mut Stream,
    ) -> Result<Option<(f64, bool)>, retail_combat::Error> {
        if !self.attempts.attempt(&plan.proc, now, |x| rng.roll(x)) {
            return Ok(None);
        }
        let start = now + rng.delay(30, 5, 0, 100);
        self.executioner
            .get_or_insert_with(|| plan.executioner.start())
            .schedule(start)?;
        if plan.threshold > 0 {
            self.strikes += 1;
        }
        let trigger = plan.threshold > 0 && self.strikes == plan.threshold;
        if trigger {
            self.strikes = 0;
        }
        Ok(Some((plan.strike.base, trigger)))
    }
}

#[test]
fn mercy_reap_and_onslaught_order() {
    let build = super::RagePlan::control_build(
        &[
            (112301, 1),
            (117381, 1),
            (117407, 1),
            (117385, 1),
            (117406, 1),
            (117417, 1),
        ],
        true,
    )
    .unwrap();
    let p = Plan::prepare(&build, CombatStats::probe(), 0.7)
        .unwrap()
        .unwrap();
    let mut s = State::default();
    let mut rng = Stream::new(1, 0);
    let mut ready = 90000;
    let mut stacks = p.executioner.start();
    for time in [15621, 17856, 26294] {
        stacks.schedule(time).unwrap();
    }
    s.executioner = Some(stacks);
    s.advance(27599).unwrap();
    let (critical, direct) = s.execute_factors(&p, 0.2);
    assert!((critical - (1. + 0.29 * 1.09)).abs() < 1e-10);
    assert_eq!(direct, 1.09);
    assert_eq!(s.execute_factors(&p, 0.99).0, 2.09);
    assert_eq!(s.target(&p, 27599), 1.);
    assert!(s
        .on_sudden_execute(&p, 27599, &mut ready, &mut rng)
        .is_some());
    assert_eq!(ready, 75000);
    assert_eq!(s.target(&p, 27599), 1.04);
    assert!(s
        .on_sudden_execute(&p, 28098, &mut ready, &mut rng)
        .is_none());
    assert!(s
        .on_sudden_execute(&p, 28099, &mut ready, &mut rng)
        .is_some());
    assert_eq!(s.target(&p, 48098), 1.05);
    assert_eq!(s.target(&p, 48099), 1.);
    assert_eq!(s.extra(88098), 3);
    assert_eq!(s.extra(88099), 0);
    s.finish(27599, 92000);
    assert_eq!(s.imminent_ms, 60500);
    s.end_storm();
    assert_eq!(s.extra(88098), 0);
}

#[test]
fn demise_needs_sudden_death() {
    let build = super::RagePlan::control_build(&[(117385, 1), (117406, 1)], true).unwrap();
    let p = Plan::prepare(&build, CombatStats::probe(), 0.7)
        .unwrap()
        .unwrap();
    assert_eq!(p.threshold, 0);
    assert!(p.reap.is_none());
}

#[test]
fn rampage_and_execute_share_reap_cooldown() {
    let build = Fury::new(&[
        (117411, 1),
        (112298, 1),
        (117406, 1),
        (117385, 1),
        (112301, 1),
    ])
    .unwrap();
    let mut plan = Plan::prepare(&build, CombatStats::probe(), 0.7)
        .unwrap()
        .unwrap();
    assert_eq!(
        (plan.rampage_min, plan.rampage_chance, plan.reap_icd),
        (3, 0.2, 500)
    );
    plan.rampage_chance = 1.;
    let mut state = State::default();
    let mut rng = Stream::new(1, 0);
    let mut ready = 0;
    assert!(state.on_rampage(&plan, 1000, 2, &mut rng).is_none());
    assert!(state.on_rampage(&plan, 1000, 3, &mut rng).is_some());
    assert!(state
        .on_sudden_execute(&plan, 1499, &mut ready, &mut rng)
        .is_none());
    assert!(state
        .on_sudden_execute(&plan, 1500, &mut ready, &mut rng)
        .is_some());
    assert!(state.on_rampage(&plan, 1999, 5, &mut rng).is_none());
    assert!(state.on_rampage(&plan, 2000, 5, &mut rng).is_some());
}
