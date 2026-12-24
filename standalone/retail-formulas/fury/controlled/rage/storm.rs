//! Bladestorm in sc_warrior.cpp:3182 and Storm Bolt at 6400.
//! The buff locks ordinary actions. It does not interrupt white swings.
use super::{spell, CombatStats, Ms, Part};
use crate::fury::Fury;
use retail_combat::{area::Area, periodic::PulseTrain, Error, Unit};
use std::num::NonZeroUsize;

pub(super) struct Plan {
    hands: [Part; 2],
    cyclone: f64,
    unhinged: Option<f64>,
    period: f64,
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
            // Unrelenting Onslaught also drives Overwhelmed on Execute
            // independently of the Bladestorm action.
            if [117383, 112198, 136074]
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
        let cyclone = build.raw(117383, 1) / 100.;
        let multiplier = (1. + build.raw(117417, 4) / 100.) * (1. + cyclone);
        let bolt = spell(107570).unwrap();
        Ok(Some(Self {
            cyclone,
            unhinged: build.entry(136074).map(|_| build.raw(136074, 2) / 100.),
            hands: [
                Part::prepare(main, false, stats, direct * multiplier),
                Part::prepare(off, true, stats, direct * multiplier),
            ],
            period,
            interval: (period / (1. + stats.haste)).round() as Ms,
            count: 1 + (length / period) as u32,
            cooldown: blade.timing.cooldown_ms.unwrap(),
            gain: resource.value / resource.divisor,
            bolt: (override_id != 0 && build.entry(112198).is_some())
                .then(|| Part::direct(bolt.id, false, stats, direct)),
            bolt_cd: (bolt.timing.cooldown_ms.unwrap() as f64 * (1. + build.raw(118850, 1) / 100.))
                as Ms,
            travel: (5000. / bolt.yards_per_second.ok_or(crate::Error::Entry)?) as Ms,
        }))
    }
}

#[derive(Default)]
pub(super) struct State {
    pub ready: Ms,
    pulses: Option<PulseTrain>,
    odd: bool,
    gap_count: u32,
    hasted_interval: Option<Ms>,
    bolt_ready: Ms,
    projectile: Option<(Ms, f64)>,
}

impl State {
    pub fn background(&self, plan: &Plan, now: Ms) -> Option<f64> {
        plan.unhinged.filter(|_| {
            self.odd && self.pulses.as_ref().and_then(PulseTrain::next_tick) == Some(now)
        })
    }
    pub fn bolt_in_flight(&self) -> bool {
        self.projectile.is_some()
    }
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
    pub fn haste(&mut self, plan: &Plan, multiplier: f64) -> Result<(), Error> {
        let interval = (plan.period * multiplier).round() as Ms;
        self.hasted_interval = Some(interval);
        if let Some(pulses) = &mut self.pulses {
            pulses
                .set_interval(interval * u64::from(plan.count - 1) / u64::from(self.gap_count))?;
        }
        Ok(())
    }
    pub fn cast(&mut self, plan: &Plan, now: Ms, extra: u16) -> Result<(), Error> {
        self.ready = now + plan.cooldown;
        // action_t rounds the hasted base interval first. Imminent
        // Demise then scales that integer interval with truncation.
        let gaps = plan.count - 1;
        let count = gaps + u32::from(extra);
        self.gap_count = count;
        let interval =
            self.hasted_interval.unwrap_or(plan.interval) * u64::from(gaps) / u64::from(count);
        self.odd = false;
        self.pulses = Some(PulseTrain::new(now, interval, count + 1)?);
        Ok(())
    }
    pub fn bolt(&mut self, plan: &Plan, now: Ms, factor: f64) {
        self.bolt_ready = now + plan.bolt_cd;
        // The fixed melee profile stands at five yards. Missile speed is
        // 30 yd/s in sc_spell_data.inc for 107570. Snapshot at launch.
        self.projectile = Some((now + plan.travel, plan.bolt.as_ref().unwrap().base * factor));
    }
    #[cfg(test)]
    pub fn resolve(
        &mut self,
        plan: &Plan,
        now: Ms,
        factor: f64,
        emit: &mut impl FnMut(u32, f64) -> Result<(), Error>,
    ) -> Result<f64, Error> {
        self.resolve_group(plan, now, factor, &[0], &mut |_, id, damage| {
            emit(id, damage)
        })
    }
    pub fn resolve_group(
        &mut self,
        plan: &Plan,
        now: Ms,
        factor: f64,
        targets: &[Unit],
        emit: &mut impl FnMut(Unit, u32, f64) -> Result<(), Error>,
    ) -> Result<f64, Error> {
        if let Some((hit, damage)) = self.projectile {
            if hit == now {
                emit(
                    *targets.first().ok_or(Error::InvalidTarget)?,
                    107570,
                    damage,
                )?;
                self.projectile = None;
            }
        }
        self.pulse(plan, now, factor, targets, targets.len(), emit)
    }

    /// The caster gains rage once. All MH impacts precede the OH sweep.
    /// Cyclone counts awake units, even those outside the hit list.
    pub fn pulse(
        &mut self,
        plan: &Plan,
        now: Ms,
        factor: f64,
        targets: &[Unit],
        awake: usize,
        emit: &mut impl FnMut(Unit, u32, f64) -> Result<(), Error>,
    ) -> Result<f64, Error> {
        if awake < targets.len() {
            return Err(Error::InvalidTarget);
        }
        let Some(seq) = &mut self.pulses else {
            return Ok(0.);
        };
        if !seq.consume(now)? {
            return Ok(0.);
        }
        self.odd = !self.odd;
        if targets.is_empty() {
            return Ok(0.);
        }
        let scale = Area {
            soft_cap: NonZeroUsize::new(8),
            full_targets: 0,
            split: false,
            max_enemies: NonZeroUsize::new(20).unwrap(),
        }
        .scale(targets.len())?;
        // The prepared per-hand amount already includes the solo bonus.
        let cyclone = if awake == 1 {
            1.
        } else {
            (1. + plan.cyclone / awake as f64) / (1. + plan.cyclone)
        };
        for part in &plan.hands {
            let base = part.base * factor * cyclone;
            for (index, &target) in targets.iter().enumerate() {
                emit(target, part.id, base * scale.at(index))?;
            }
        }
        Ok(plan.gain)
    }
}

#[test]
fn live_opening_ticks_and_projectile() {
    for (haste, hero, interval) in [(0., false, 1000), (561. / 4400., true, 887)] {
        let mut stats = CombatStats::probe();
        stats.haste = haste;
        let mut entries = vec![(112198, 1), (112284, 1)];
        if hero {
            entries.push((117417, 1));
        }
        let build = Fury::new(&entries).unwrap();
        let p = Plan::prepare(&build, stats, 0.7).unwrap().unwrap();
        let mut state = State::default();
        state.cast(&p, 0, 0).unwrap();
        assert_eq!(state.ready, 90000);
        for i in 0..5 {
            let time = i * interval;
            assert_eq!(state.next(Ms::MAX), time);
            let mut ids = Vec::new();
            let gain = state
                .resolve(&p, time, 1., &mut |id, _| {
                    ids.push(id);
                    Ok(())
                })
                .unwrap();
            assert_eq!((ids, gain), (vec![50622, 95738], 5.));
            if i == 1 {
                assert_eq!(state.can_bolt(&p, 1332), hero);
                if hero {
                    state.bolt(&p, 1332, 1.);
                    assert!(!state.can_bolt(&p, 1333));
                    assert_eq!(state.next(Ms::MAX), 1498);
                    let mut hit = None;
                    state
                        .resolve(&p, 1498, 1., &mut |id, amount| {
                            hit = Some((id, amount));
                            Ok(())
                        })
                        .unwrap();
                    let (id, amount) = hit.unwrap();
                    assert_eq!(id, 107570);
                    assert!((amount * 2. - 694.635060).abs() < 1e-5);
                }
            }
        }
        assert!(!state.active());
        assert_eq!(state.next(Ms::MAX), Ms::MAX);
    }
}

#[test]
fn demise_uses_rounded_base_then_truncates() {
    let mut stats = CombatStats::probe();
    stats.haste = 561. / 4400.;
    let build = Fury::new(&[(112284, 1), (117417, 1), (117385, 1)]).unwrap();
    let plan = Plan::prepare(&build, stats, 0.7).unwrap().unwrap();
    let mut s = State::default();
    s.cast(&plan, 91657, 3).unwrap();
    for i in 0..8 {
        let now = 91657 + i * 506;
        assert_eq!(s.next(Ms::MAX), now);
        assert_eq!(s.resolve(&plan, now, 1., &mut |_, _| Ok(())).unwrap(), 5.);
    }
    assert!(!s.active());
}

#[test]
fn unhinged_haste_changes_the_number_of_attacks() {
    let build = Fury::new(&[(112284, 1), (117417, 1), (136074, 1)]).unwrap();
    let plan = Plan::prepare(&build, CombatStats::probe(), 0.7)
        .unwrap()
        .unwrap();
    let mut state = State::default();
    state.cast(&plan, 0, 0).unwrap();
    let mut attacks = Vec::new();
    for now in [0, 993, 1986, 2849, 3712, 3972] {
        assert_eq!(state.next(Ms::MAX), now);
        if state.background(&plan, now).is_some() {
            attacks.push(now);
        }
        state.resolve(&plan, now, 1., &mut |_, _| Ok(())).unwrap();
        if now == 993 {
            state.haste(&plan, 0.8630920271873989).unwrap();
        }
    }
    assert_eq!(attacks, [993, 2849, 3972]);
    assert!(!state.active());
    state.haste(&plan, 0.814237761497546).unwrap();
    state.cast(&plan, 92155, 3).unwrap();
    for i in 0..8 {
        if i == 6 {
            state.haste(&plan, 0.8298961799878835).unwrap();
        }
        let now = 92155 + 465 * i;
        assert_eq!(state.next(Ms::MAX), now);
        state.resolve(&plan, now, 1., &mut |_, _| Ok(())).unwrap();
    }
    assert!(!state.active());
}
