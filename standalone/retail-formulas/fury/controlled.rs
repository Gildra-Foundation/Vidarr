//! Two-action reference model for tests/controlled.simc.
//! Only the fixed level-90 probe stats are supported. No gear ranking.
use super::{Fury, Strike, StrikePlan};
use retail_combat::{Actor, Error, Event, Kind, Ms, Output, Sink, Window};

/// Timing and stats for the two identical weapons in the fixture.
/// Haste reduces 4500/8000 ms cooldowns and 1500 ms GCD. No queue jitter.
const BT_CD: Ms = 4466;
const RB_CD: Ms = 7940;
const GCD: Ms = 1488;
const ENRAGE: Ms = 4000;
const CRIT: f64 = 0.05 + 133. / 4600.;
const AFTER_ARMOR: f64 = 0.7;

pub struct Plan {
    strikes: StrikePlan,
    proc_chance: f64,
    crit_bonus: f64,
    bt_crit: f64,
    extension: Ms,
}

impl Plan {
    pub fn prepare() -> Self {
        let build = Fury::new(&[(112266, 2), (112292, 2), (112299, 2)]).unwrap();
        let spite = build
            .entry(112266)
            .unwrap()
            .effects()
            .find(|e| e.effect.index == 2)
            .unwrap();
        let Ok(crate::Value::Number(crate::Op::Multiplier, crit_bonus)) =
            spite.evaluate(crate::Stats::default())
        else {
            unreachable!()
        };
        Self {
            strikes: StrikePlan::prepare(1427., 1427., 8., 2, 2).unwrap(),
            proc_chance: build.trigger_chance(Strike::Bloodthirst, false).unwrap(),
            crit_bonus,
            bt_crit: CRIT + build.raw(112292, 1) / 100.,
            extension: (build.extension_seconds(true, false) * 1000.) as Ms,
        }
    }

    pub fn start(&self) -> Rotation<'_> {
        Rotation {
            plan: self,
            bt: 0,
            rb: 0,
            gcd: 0,
            states: vec![(0, 1.)],
            scratch: Vec::with_capacity(8),
            casts: [0; 2],
        }
    }
}

pub struct Rotation<'a> {
    plan: &'a Plan,
    bt: Ms,
    rb: Ms,
    gcd: Ms,
    // Distribution of absolute Enrage expiration times.
    states: Vec<(Ms, f64)>,
    scratch: Vec<(Ms, f64)>,
    pub casts: [usize; 2],
}

impl Rotation<'_> {
    fn after_bloodthirst(&mut self, now: Ms) {
        self.scratch.clear();
        let p = self.plan;
        for &(until, mass) in &self.states {
            for (trigger, prob) in [(true, p.proc_chance), (false, 1. - p.proc_chance)] {
                let end = if trigger { now + ENRAGE } else { until };
                for (n, crit) in [(1, 1. - p.bt_crit), (2, p.bt_crit)] {
                    let expiry = if end > now { end + n * p.extension } else { 0 };
                    let weight = mass * prob * crit;
                    if let Some((_, w)) = self.scratch.iter_mut().find(|(t, _)| *t == expiry) {
                        *w += weight;
                    } else {
                        self.scratch.push((expiry, weight))
                    }
                }
            }
        }
        std::mem::swap(&mut self.states, &mut self.scratch);
    }
}

impl Actor for Rotation<'_> {
    fn step<S: Sink>(
        &mut self,
        now: Ms,
        w: &Window<'_>,
        out: &mut Output<'_, S>,
    ) -> Result<Option<Ms>, Error> {
        if w.phase.enemies.len() != 1 || !w.phase.in_melee || w.phase.moving || w.end > 3_600_000 {
            return Err(Error::Unsupported);
        }
        let ready = self.gcd.max(self.bt.min(self.rb));
        if ready > now {
            return Ok(Some(ready));
        }
        let enraged: f64 = self
            .states
            .iter()
            .filter(|(t, _)| *t > now)
            .map(|(_, mass)| mass)
            .sum();
        let mut hit = |spell, crit: f64| {
            let damage = |active| self.plan.strikes.direct(spell, active).unwrap();
            let base = damage(false) * (1. - enraged) + damage(true) * enraged;
            out.emit(Event {
                source: 0,
                target: w.phase.enemies[0],
                spell,
                kind: Kind::Damage,
                amount: base * AFTER_ARMOR * (1. + crit * self.plan.crit_bonus),
            })
        };
        if now >= self.bt {
            hit(23881, self.plan.bt_crit)?;
            self.after_bloodthirst(now);
            self.bt = now + BT_CD;
            self.casts[0] += 1;
        } else {
            hit(96103, CRIT)?;
            hit(85384, CRIT)?;
            self.rb = now + RB_CD;
            self.casts[1] += 1;
        }
        self.gcd = now + GCD;
        Ok(Some(self.gcd.max(self.bt.min(self.rb))))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use retail_combat::{Encounter, Phase};
    #[test]
    fn transition_conserves_probability_and_expires() {
        let plan = Plan::prepare();
        let mut actor = plan.start();
        for i in 0..800 {
            let now = i * BT_CD;
            actor.after_bloodthirst(now);
            let total: f64 = actor.states.iter().map(|(_, mass)| mass).sum();
            assert!((total - 1.).abs() < 1e-12);
            let active: f64 = actor
                .states
                .iter()
                .filter(|(t, _)| *t > now + BT_CD)
                .map(|(_, p)| p)
                .sum();
            assert!((active - 0.3).abs() < 1e-12);
        }
    }
    #[test]
    fn stable_schedule_and_unsupported_modes() {
        let plan = Plan::prepare();
        let mut p = Phase {
            duration: 180000,
            enemies: vec![1],
            moving: false,
            in_melee: true,
        };
        let sim = Encounter::new(vec![p.clone()]).unwrap();
        let mut actor = plan.start();
        let dps = sim.dps(&mut actor).unwrap();
        assert_eq!(actor.casts, [41, 20]);
        assert_eq!(sim.dps(&mut plan.start()), Ok(dps));
        p.enemies.push(2);
        assert_eq!(
            Encounter::new(vec![p]).unwrap().dps(&mut plan.start()),
            Err(Error::Unsupported)
        );
    }
}
