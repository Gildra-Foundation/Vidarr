//! Single-target Bladestorm in sc_warrior.cpp:3182 and Storm Bolt at 6400.
//! The buff locks ordinary actions. It does not interrupt white swings.
use super::{spell, CombatStats, Ms, Part};
use crate::fury::Fury;
use retail_combat::{periodic::PulseTrain, Error};

pub(super) struct Plan {
    hands: [Part; 2],
    interval: Ms,
    count: u32,
    cooldown: Ms,
    gain: f64,
    bolt: Option<Part>,
    bolt_cd: Ms,
    travel: Ms,
}

impl Plan {
    pub fn prepare(
        build: &Fury,
        stats: CombatStats,
        direct: f64,
    ) -> Result<Option<Self>, crate::Error> {
        if build.entry(112284).is_none() {
            if [117417, 117383, 112198]
                .iter()
                .any(|&id| build.entry(id).is_some())
            {
                return Err(crate::Error::Entry);
            }
            return Ok(None);
        }
        let override_id = build.raw(117417, 3) as u32;
        let id = if override_id == 0 {
            227847
        } else {
            override_id
        };
        let blade = spell(id).ok_or(crate::Error::Entry)?;
        let main = &blade.effects[0];
        let mh = spell(main.trigger).unwrap();
        let off = &mh.effects[1];
        let resource = &mh.effects[2];
        let length = super::super::duration(id) as f64 + crate::fury::raw(137050, 8);
        let period = main.period * 1000.;
        if period <= 0. || length <= 0. || length % period != 0. {
            return Err(crate::Error::Entry);
        }
        let multiplier = (1. + build.raw(117417, 4) / 100.) * (1. + build.raw(117383, 1) / 100.);
        let bolt = spell(107570).unwrap();
        Ok(Some(Self {
            hands: [
                Part::prepare(main, false, stats, direct * multiplier),
                Part::prepare(off, true, stats, direct * multiplier),
            ],
            interval: (period / (1. + stats.haste)) as Ms,
            count: 1 + (length / period) as u32,
            cooldown: blade.timing.cooldown_ms.unwrap(),
            gain: resource.value / resource.divisor,
            bolt: (override_id != 0 && build.entry(112198).is_some())
                .then(|| Part::direct(bolt.id, false, stats, direct)),
            bolt_cd: bolt.timing.cooldown_ms.unwrap(),
            travel: (5000. / bolt.yards_per_second.ok_or(crate::Error::Entry)?) as Ms,
        }))
    }
}

#[derive(Default)]
pub(super) struct State {
    pub ready: Ms,
    pulses: Option<PulseTrain>,
    bolt_ready: Ms,
    projectile: Option<(Ms, f64)>,
}

impl State {
    pub fn active(&self) -> bool {
        self.pulses
            .as_ref()
            .and_then(PulseTrain::next_tick)
            .is_some()
    }
    pub fn can_bolt(&self, plan: &Plan, now: Ms) -> bool {
        self.active() && plan.bolt.is_some() && self.bolt_ready <= now
    }
    pub fn next(&self, fallback: Ms) -> Ms {
        let t = self
            .pulses
            .as_ref()
            .and_then(PulseTrain::next_tick)
            .map_or(fallback, |t| t.min(fallback));
        self.projectile.map_or(t, |(hit, _)| hit.min(t))
    }
    pub fn cast(&mut self, plan: &Plan, now: Ms) -> Result<(), Error> {
        self.ready = now + plan.cooldown;
        self.pulses = Some(PulseTrain::new(now, plan.interval, plan.count)?);
        Ok(())
    }
    pub fn bolt(&mut self, plan: &Plan, now: Ms, factor: f64) {
        self.bolt_ready = now + plan.bolt_cd;
        // The fixed melee profile stands at five yards. Missile speed is
        // 30 yd/s in sc_spell_data.inc for 107570. Snapshot at launch.
        self.projectile = Some((now + plan.travel, plan.bolt.as_ref().unwrap().base * factor));
    }
    pub fn resolve(
        &mut self,
        plan: &Plan,
        now: Ms,
        factor: f64,
        emit: &mut impl FnMut(u32, f64) -> Result<(), Error>,
    ) -> Result<f64, Error> {
        if let Some((hit, damage)) = self.projectile {
            if hit == now {
                emit(107570, damage)?;
                self.projectile = None;
            }
        }
        if let Some(seq) = &mut self.pulses {
            if seq.consume(now)? {
                for part in &plan.hands {
                    emit(part.id, part.base * factor)?;
                }
                return Ok(plan.gain);
            }
        }
        Ok(0.)
    }
}
