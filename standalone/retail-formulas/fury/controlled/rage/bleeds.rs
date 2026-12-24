use super::super::{duration, Bleed, Fury};
use super::{spell, CombatStats, Error, Fighter, Ms};
use crate::fury::raw;
use retail_combat::periodic::{Refresh, RefreshedTicks};

struct Wound {
    damage: Bleed,
    timer: RefreshedTicks,
    interval: Ms,
}
impl Wound {
    fn new(id: u32, policy: Refresh, stats: CombatStats) -> Result<Self, crate::Error> {
        let damage = Bleed::prepare(id, stats)?;
        let interval = spell(id)
            .unwrap()
            .effects()
            .find(|e| e.effect.op == crate::Op::DamageTick)
            .unwrap()
            .effect
            .period;
        let timer = RefreshedTicks::new(policy, (interval * 1000.) as Ms, duration(id))
            .map_err(|_| crate::Error::Entry)?;
        Ok(Self {
            damage,
            timer,
            interval: (interval * 1000.) as Ms,
        })
    }
}
#[derive(Default)]
pub(super) struct Plan {
    wounds: [Option<Wound>; 3],
    icd: Ms,
    gain: f64,
    buff: Ms,
    bonus: f64,
}
impl Plan {
    pub fn prepare(build: &Fury, stats: CombatStats) -> Result<Self, crate::Error> {
        let mut p = Self::default();
        if build.entry(112271).is_some() {
            p.wounds[0] = Some(Wound::new(385042, Refresh::Pandemic, stats)?);
            p.icd = spell(383959).unwrap().timing.internal_ms.unwrap();
            p.gain = raw(383978, 1) / 10.;
        }
        if build.entry(136451).is_some() {
            p.wounds[1] = Some(Wound::new(262115, Refresh::Rolling, stats)?);
        }
        if build.entry(137472).is_some() {
            p.wounds[2] = Some(Wound::new(388539, Refresh::Pandemic, stats)?);
        }
        if build.entry(112270).is_some() {
            p.buff = duration(1265406);
            p.bonus = raw(1265406, 1) / 100.;
        }
        Ok(p)
    }
    pub fn has_deep_wounds(&self) -> bool {
        self.wounds[1].is_some()
    }
    pub fn has_rend(&self) -> bool {
        self.wounds[2].is_some()
    }
    pub fn start(&self) -> State {
        State {
            timers: self
                .wounds
                .each_ref()
                .map(|w| w.as_ref().map(|v| v.timer.clone())),
            ready: 0,
            until: 0,
        }
    }
}
pub(super) struct State {
    timers: [Option<RefreshedTicks>; 3],
    ready: Ms,
    until: Ms,
}
impl State {
    pub fn next(&self) -> Ms {
        self.timers
            .iter()
            .flatten()
            .filter_map(|t| t.next_tick())
            .min()
            .unwrap_or(Ms::MAX)
    }
    pub fn execute(&mut self, now: Ms) -> Result<(), Error> {
        if let Some(t) = &mut self.timers[1] {
            t.apply(now)?;
        }
        Ok(())
    }
    pub fn rend(&mut self, plan: &Plan, now: Ms, haste: f64) -> Result<(), Error> {
        if let Some(t) = &mut self.timers[2] {
            t.set_cadence((plan.wounds[2].as_ref().unwrap().interval as f64 * haste) as Ms)?;
            t.apply(now)?;
        }
        Ok(())
    }
    pub fn factor(&self, p: &Plan, now: Ms) -> f64 {
        if now < self.until {
            1. + p.bonus
        } else {
            1.
        }
    }
    pub fn tick(
        &mut self,
        p: &Plan,
        now: Ms,
        active: f64,
        crit: f64,
        haste: f64,
        emit: &mut impl FnMut(u32, f64) -> Result<(), Error>,
    ) -> Result<(), Error> {
        let factor = self.factor(p, now);
        for (i, id) in [385042, 262115, 388539].into_iter().enumerate() {
            if let Some(t) = &mut self.timers[i] {
                if i == 2 {
                    t.set_cadence((p.wounds[i].as_ref().unwrap().interval as f64 * haste) as Ms)?;
                }
                if let Some(weight) = t.consume(now)? {
                    emit(
                        id,
                        p.wounds[i].as_ref().unwrap().damage.amount(active, crit) * factor * weight,
                    )?;
                }
            }
        }
        Ok(())
    }
}
impl Fighter<'_> {
    // A single crit roll drives Gushing Wound, resource gain and Deft Experience.
    pub(super) fn blood_hit(&mut self, now: Ms, empowered: bool) -> Result<(), Error> {
        let p = &self.plan.bleeds;
        self.bleeds.until = now + p.buff;
        if let Some(t) = &mut self.bleeds.timers[0] {
            let common = self.rotation.plan;
            let chance = common.bt_crit
                + self.rotation.temporary_crit
                + if empowered {
                    common.abandon.as_ref().unwrap().bonus_crit + self.rotation.jade_crit(now)
                } else {
                    0.
                };
            let crit = self.rng.roll(chance.min(1.));
            self.rotation.sampled_crit = Some(crit);
            if crit {
                t.apply(now)?;
                if self.bleeds.ready <= now {
                    self.bleeds.ready = now + p.icd;
                    self.gain(p.gain * if empowered { self.plan.swing_bonus } else { 1. });
                }
            }
        }
        Ok(())
    }
}
