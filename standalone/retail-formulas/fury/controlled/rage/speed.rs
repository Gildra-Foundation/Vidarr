//! Prepared haste combinations. Table index is the stack count plus
//! offsets for each selected binary aura. No spell lookups during combat.
use super::{execute, spell, CombatStats, Fighter, Ms, Weapon};
use retail_combat::{
    haste::Change,
    stacks::{StackRule, TimedStacks},
    Error,
};

pub(super) struct Clock {
    pub multiplier: f64,
    pub swings: [[Ms; 2]; 4],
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
pub(super) struct Wild {
    pub duration: Ms,
    pub cooldown: Ms,
}
pub(super) struct Plan {
    bloodlust: Option<(crate::raid::Bloodlust, usize)>,
    pub wild: Option<Wild>,
    rates: [f64; 4],
    pub duration: Option<Ms>,
    pub surge: Option<Surge>,
    pub frenzy: Option<StackRule>,
    enrage_offset: usize,
    euphoria_offset: usize,
    pub clocks: Vec<Clock>,
    pub gear_offset: usize,
    pub ritual_offset: usize,
    pub enchant_offset: usize,
}

fn factory(
    weapons: [Weapon; 2],
    rates: [f64; 4],
    build: &crate::fury::Fury,
) -> impl Fn(f64) -> Clock + '_ {
    let stance = if build.entry(134031).is_some() {
        1. + super::super::super::raw(386196, 6) / 100.
    } else {
        1.
    };
    let bt = spell(23881).unwrap().timing;
    let rb = spell(85288).unwrap().timing;
    let execute = execute::Clock::factory(build);
    move |rate: f64| {
        let interval = |ms: Ms| (ms as f64 / rate) as Ms;
        Clock {
            multiplier: rate.recip(),
            swings: rates.map(|r| weapons.map(|w| (w.speed_ms as f64 / (rate * stance * r)) as Ms)),
            gcd: interval(bt.gcd_ms.unwrap()).max(750),
            bt: interval(bt.cooldown_ms.unwrap()),
            rb: interval(rb.charges.unwrap().recharge_ms),
            execute: execute(rate),
        }
    }
}

impl Plan {
    /// Append the hasted block only once all equipment combinations exist.
    pub(super) fn add_bloodlust(
        &mut self,
        b: crate::raid::Bloodlust,
        weapons: [Weapon; 2],
        build: &crate::fury::Fury,
    ) {
        let offset = self.clocks.len();
        let make_clock = factory(weapons, self.rates, build);
        self.clocks.reserve(offset);
        for i in 0..offset {
            let rate = self.clocks[i].multiplier.recip() * b.factor;
            self.clocks.push(make_clock(rate));
        }
        self.bloodlust = Some((b, offset));
    }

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
        let wild = has(112224).then(|| Wild {
            duration: super::super::duration(392778),
            cooldown: spell(382946).unwrap().timing.internal_ms.unwrap(),
        });
        let fast = 1. + build.raw(112224, 2) / 100.;
        let rush = surge.as_ref().map_or(1., |s| s.speed);
        let rates = [1., rush, fast, rush * fast];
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
        let enrages = 1 + usize::from(enrage_offset > 0);
        let euphorias = 1 + usize::from(duration.is_some());
        let mut clocks = Vec::with_capacity(stacks * enrages * euphorias);
        let make_clock = factory(weapons, rates, build);
        let per_stack = build.raw(112275, 1) / 100.;
        let factor = |id| 1. + super::super::super::raw(id, 1) / 100.;
        let enrage = [1., factor(184362)];
        let euphoria = [1., factor(1270731)];
        for &eup in &euphoria[..euphorias] {
            for &enr in &enrage[..enrages] {
                for count in 0..stacks {
                    let rate = (1. + stats.haste) * (1. + per_stack * count as f64) * enr * eup;
                    clocks.push(make_clock(rate));
                }
            }
        }
        Ok(Self {
            bloodlust: None,
            duration,
            wild,
            rates,
            surge,
            frenzy,
            enrage_offset,
            euphoria_offset,
            clocks,
            gear_offset: 0,
            ritual_offset: 0,
            enchant_offset: 0,
        })
    }
}
pub(super) struct State {
    pub frenzy: Option<TimedStacks>,
    pub index: usize,
    pub gear: usize,
    lust_event: Ms,
    pub ritual_end: Ms,
    pub enchant_end: Ms,
    pub enrage_end: Ms,
    pub euphoria_end: Ms,
    pub surge_end: Ms,
    pub surge_active: bool,
    pub wild_ready: Ms,
    pub wild_end: Ms,
    pub wild_active: bool,
}
impl State {
    pub fn new(plan: Option<&Plan>) -> Self {
        Self {
            frenzy: plan.and_then(|p| p.frenzy).map(StackRule::start),
            index: 0,
            gear: 0,
            lust_event: plan
                .and_then(|p| p.bloodlust)
                .map_or(Ms::MAX, |(b, _)| b.start()),
            ritual_end: Ms::MAX,
            enchant_end: Ms::MAX,
            enrage_end: Ms::MAX,
            euphoria_end: Ms::MAX,
            surge_end: Ms::MAX,
            surge_active: false,
            wild_active: false,
            wild_end: Ms::MAX,
            wild_ready: 0,
        }
    }
    pub fn attack_index(&self) -> usize {
        usize::from(self.surge_active) + 2 * usize::from(self.wild_active)
    }
    pub fn next(&self) -> Ms {
        self.enrage_end
            .min(self.lust_event)
            .min(self.ritual_end)
            .min(self.enchant_end)
            .min(self.euphoria_end)
            .min(self.surge_end)
            .min(self.wild_end)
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
    if due <= now || due == Ms::MAX {
        return Ok(due);
    }
    Ok(delta.swing(now, due)?.max(now + 1))
}

#[test]
fn expiration_does_not_postpone_a_due_swing() {
    let slow = Change::new(1. / 1.15, 1.).unwrap();
    let fast = Change::new(1., 1. / 1.15).unwrap();
    assert_eq!(swing_at(slow, 11972, Ms::MAX), Ok(Ms::MAX));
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
        if state.ritual_end <= now {
            state.ritual_end = Ms::MAX;
        }
        if state.enchant_end <= now {
            state.enchant_end = Ms::MAX;
        }
        let lust = plan.bloodlust.map_or(0, |(b, offset)| {
            state.lust_event = b.next_boundary(now).unwrap_or(Ms::MAX);
            if b.active(now) {
                offset
            } else {
                0
            }
        });
        let index = count
            + lust
            + state.gear * plan.gear_offset
            + plan.ritual_offset * usize::from(state.ritual_end != Ms::MAX)
            + plan.enchant_offset * usize::from(state.enchant_end != Ms::MAX)
            + plan.enrage_offset * usize::from(state.enrage_end != Ms::MAX)
            + plan.euphoria_offset * usize::from(state.euphoria_end != Ms::MAX);
        if state.surge_end <= now {
            state.surge_end = Ms::MAX;
        }
        let surge = state.surge_end != Ms::MAX;
        if state.wild_end <= now {
            state.wild_end = Ms::MAX;
        }
        let wild = state.wild_end != Ms::MAX;
        if index == state.index && surge == state.surge_active && wild == state.wild_active {
            return Ok(());
        }
        let clock = &plan.clocks[index];
        let old = plan.clocks[state.index].multiplier;
        let old_rate = plan.rates[state.attack_index()];
        state.surge_active = surge;
        state.wild_active = wild;
        let swings = Change::new(
            old / old_rate,
            clock.multiplier / plan.rates[state.attack_index()],
        )?;
        for swing in &mut self.swings {
            *swing = swing_at(swings, now, *swing)?;
        }
        state.index = index;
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

#[test]
fn delayed_lust_retimes_pending_attacks_without_losing_enrage() {
    let slayer =
        super::SlayerTalents::from_profile(include_str!("../../../../fury-poc/inputs/MID1.simc"))
            .unwrap();
    let plan = slayer
        .prepare_with_raid(
            CombatStats::probe(),
            868.,
            [Weapon {
                speed_ms: 3600,
                average: 335.5,
            }; 2],
            0.,
            super::PlateSlots([1, 2, 3, 4, 5, 6, 7, 8]),
            Default::default(),
            crate::raid::Raid {
                bloodlust: Some(crate::raid::Bloodlust::at(5000).unwrap()),
                ..Default::default()
            },
        )
        .unwrap();
    let speed = plan.speed.as_ref().unwrap();
    let mut actor = plan.start(1, 0);
    actor.speed.enrage_end = 48_000;
    actor.update_speed(4_999).unwrap();
    let normal = actor.speed.index;
    assert_ne!(normal, 0);
    assert_eq!(actor.speed.next(), 5_000);
    actor.swings = [5_000, 6_300];
    actor.rotation.bt = 6_300;
    actor.update_speed(5_000).unwrap();
    assert_eq!(actor.speed.index, normal + speed.clocks.len() / 2);
    assert_eq!(actor.speed.next(), 45_000);
    assert_eq!(actor.swings[0], 5_000);
    assert!(actor.swings[1].abs_diff(6_000) <= 1);
    assert!(actor.rotation.bt.abs_diff(6_000) <= 1);
    actor.swings = [46_000; 2];
    actor.rotation.bt = 46_000;
    actor.update_speed(45_000).unwrap();
    assert_eq!(actor.speed.index, normal);
    assert_eq!(actor.speed.next(), 48_000);
    assert!(actor.swings[1].abs_diff(46_300) <= 1);
    assert!(actor.rotation.bt.abs_diff(46_300) <= 1);
}

#[test]
fn focus_prepares_each_stack_with_weapon_and_bloodlust() {
    use crate::{fury::controlled::ProbeRace, trinkets::keeper};
    let slayer =
        super::SlayerTalents::from_profile(include_str!("../../../../fury-poc/inputs/MID1.simc"))
            .unwrap();
    let (stats, ap) = ProbeRace::Dwarf
        .stats(1000., [800., 760., 1300., 220.], [120.; 2])
        .unwrap();
    let weapons = [Weapon {
        speed_ms: 3600,
        average: 432.,
    }; 2];
    let prepare = |level| {
        slayer.prepare_with_raid(
            stats,
            ap,
            weapons,
            2300.,
            super::PlateSlots([1, 2, 3, 4, 5, 6, 7, 8]),
            super::EquipmentEffects {
                weapon_enchants: [None, Some(7983)],
                keeper_level: Some(level),
                ..Default::default()
            },
            crate::raid::Raid {
                bloodlust: Some(crate::raid::Bloodlust::at(0).unwrap()),
                ..Default::default()
            },
        )
    };
    assert!(prepare(keeper::LEVEL - 1).is_err());
    let plan = prepare(keeper::LEVEL).unwrap();
    let s = plan.speed.as_ref().unwrap();
    assert_eq!(s.gear_offset, 2 * s.enchant_offset);
    assert_eq!(s.clocks.len(), 2 * (keeper::CAP + 1) * s.gear_offset);
    for lust in [0, s.clocks.len() / 2] {
        let clock = |n: usize, ench: usize| {
            s.clocks[lust + n * s.gear_offset + ench * s.enchant_offset].multiplier
        };
        for n in 1..=keeper::CAP {
            assert!(clock(n, 1) < clock(n, 0));
            assert!(clock(n, 0) < clock(n - 1, 0));
        }
    }
}
