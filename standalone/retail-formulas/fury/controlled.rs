//! Two-action reference model for tests/controlled.simc.
//! Takes already converted stats. Only the probe talents and action list are supported.
use super::{Fury, Strike, StrikePlan};
use retail_combat::{Actor, Error, Event, Kind, Ms, Output, Sink, Window};

/// Fully converted combat stats. Haste, crit and versatility are fractions.
#[derive(Clone, Copy)]
pub struct CombatStats {
    pub main_ap: f64,
    pub off_ap: f64,
    pub mastery_points: f64,
    pub crit: f64,
    pub haste: f64,
    pub versatility: f64,
    pub armor_reduction: f64,
}
impl CombatStats {
    pub fn probe() -> Self {
        Self {
            main_ap: 1427.,
            off_ap: 1427.,
            mastery_points: 8.,
            crit: 0.05 + 133. / 4600.,
            haste: 33. / 4400.,
            versatility: 0.,
            armor_reduction: 0.3,
        }
    }
}
fn duration(id: u32) -> Ms {
    let Some(crate::Lifetime::Finite(t)) = crate::spell(id).unwrap().timing.duration else {
        panic!("missing duration for {id}")
    };
    t
}

pub struct Plan {
    strikes: StrikePlan,
    bt_cd: Ms,
    rb_cd: Ms,
    gcd: Ms,
    enrage: Ms,
    direct_factor: f64,
    crit: f64,
    proc_chance: f64,
    crit_bonus: f64,
    bt_crit: f64,
    extension: Ms,
}

impl Plan {
    pub fn prepare() -> Self {
        Self::from_stats(CombatStats::probe()).unwrap()
    }
    pub fn from_stats(stats: CombatStats) -> Result<Self, crate::Error> {
        if ![
            stats.crit,
            stats.armor_reduction,
            stats.haste,
            stats.versatility,
        ]
        .iter()
        .all(|v| v.is_finite() && *v >= 0.)
            || stats.crit > 1.
            || stats.armor_reduction > 1.
            || stats.haste > 1.
            || stats.versatility > 1.
        {
            return Err(crate::Error::Stats);
        }
        let bt = crate::spell(23881).unwrap().timing;
        let rb = crate::spell(85288).unwrap().timing;
        let hasted = |t: Ms| (t as f64 / (1. + stats.haste)) as Ms;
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
        Ok(Self {
            strikes: StrikePlan::prepare(stats.main_ap, stats.off_ap, stats.mastery_points, 2, 2)?,
            bt_cd: hasted(bt.cooldown_ms.unwrap()),
            rb_cd: hasted(rb.charges.unwrap().recharge_ms),
            gcd: hasted(bt.gcd_ms.unwrap()).max(750),
            enrage: duration(184362),
            crit: stats.crit,
            direct_factor: (1. - stats.armor_reduction) * (1. + stats.versatility),
            proc_chance: build.trigger_chance(Strike::Bloodthirst, false).unwrap(),
            crit_bonus,
            bt_crit: (stats.crit + build.raw(112292, 1) / 100.).min(1.),
            extension: (build.extension_seconds(true, false) * 1000.) as Ms,
        })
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
                let end = if trigger { now + p.enrage } else { until };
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
                amount: base * self.plan.direct_factor * (1. + crit * self.plan.crit_bonus),
            })
        };
        if now >= self.bt {
            hit(23881, self.plan.bt_crit)?;
            self.after_bloodthirst(now);
            self.bt = now + self.plan.bt_cd;
            self.casts[0] += 1;
        } else {
            hit(96103, self.plan.crit)?;
            hit(85384, self.plan.crit)?;
            self.rb = now + self.plan.rb_cd;
            self.casts[1] += 1;
        }
        self.gcd = now + self.plan.gcd;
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
            let now = i * plan.bt_cd;
            actor.after_bloodthirst(now);
            let total: f64 = actor.states.iter().map(|(_, mass)| mass).sum();
            assert!((total - 1.).abs() < 1e-12);
            let active: f64 = actor
                .states
                .iter()
                .filter(|(t, _)| *t > now + plan.bt_cd)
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
#[cfg(test)]
#[test]
fn prepared_stats_change_timing_and_damage_independently() {
    let mut stats = CombatStats::probe();
    let p = Plan::from_stats(stats).unwrap();
    assert_eq!(
        (p.bt_cd, p.rb_cd, p.gcd, p.enrage),
        (4466, 7940, 1488, 4000)
    );
    stats.haste = 0.;
    stats.versatility = 0.1;
    let q = Plan::from_stats(stats).unwrap();
    assert_eq!((q.bt_cd, q.rb_cd, q.gcd), (4500, 8000, 1500));
    assert!((q.direct_factor / p.direct_factor - 1.1).abs() < 1e-12);
    stats.crit = f64::NAN;
    assert!(Plan::from_stats(stats).is_err());
}
