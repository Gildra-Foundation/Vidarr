//! Odyn's Fury has a fixed, unhasted cooldown. Its last periodic tick
//! precedes the earliest legal recast. The cooldown alone therefore
//! determines all pending ticks, even across a Recklessness renewal.
use super::super::{
    wounds::storm::{Source, TickLaw},
    Action, Effect,
};
use super::{berserk::Frame, Failure, Model, State};
use crate::{fury::odyn::Odyn, Error, Ms};

#[derive(Clone, Copy)]
pub(in crate::fury::rotation) struct Cast {
    pub spell: Odyn,
    cooldown: u32,
    pub offsets: [u64; 4],
}

impl Cast {
    pub fn new(spell: Odyn, gcd_us: u64) -> Result<Self, Error> {
        let cooldown = spell
            .cooldown_ms
            .checked_mul(3000)
            .ok_or(Error::Overflow)?
            .try_into()
            .map_err(|_| Error::Overflow)?;
        if spell.delay_us.iter().any(|&us| us >= gcd_us)
            || spell.bleed.period_us == 0
            || spell.bleed.duration_us != 4 * spell.bleed.period_us
            || spell.bleed.duration_us + spell.delay_us[0] >= u64::from(cooldown) / 3
        {
            return Err(Error::Entry);
        }
        // M70 sc_warrior.cpp:5379-5389 triggers Enrage and executes all
        // four child actions synchronously. Keep the table delays for
        // a separate sensitivity measurement.
        Ok(Self {
            spell,
            cooldown,
            offsets: [0; 4],
        })
    }

    /// Cut a wait short at the first allowed decision after readiness.
    /// No damage or extra resource grant is inserted during the wait.
    pub fn wait(left: u32, gcd_us: u64, gcd_ms: Ms) -> Ms {
        u64::from(left).div_ceil(gcd_us) * (gcd_ms / 3)
    }

    pub fn pending(self, left: u32) -> u64 {
        let age = u64::from(self.cooldown - left);
        let elapsed = age.saturating_sub(3 * self.offsets[0]);
        4u64.saturating_sub(elapsed / (3 * self.spell.bleed.period_us))
    }

    /// Return the next cooldown and tick offsets in (0, length]. The
    /// right endpoint belongs to the old decision, never to both rows.
    fn interval(self, left: u32, cast: bool, length: u64) -> Result<(u32, u64, u64), Failure> {
        if left > self.cooldown || (cast && left != 0) {
            return Err(crate::markov::Error::InvalidLaw.into());
        }
        let start = if cast { self.cooldown } else { left };
        let next = u64::from(start).saturating_sub(length) as u32;
        let age = u64::from(self.cooldown - start);
        let period = 3 * self.spell.bleed.period_us;
        let lag = 3 * self.offsets[0];
        if age >= 4 * period + lag {
            return Ok((next, 0, 0));
        }
        let first = age.saturating_sub(lag) / period + 1;
        let last = ((age + length).saturating_sub(lag) / period).min(4);
        Ok((next, lag + first * period - age, last + 1 - first))
    }

    pub fn reward(
        self,
        model: &Model,
        state: State,
        action: Option<Action>,
        effects: &[Effect; 4],
        source: &Source,
        frame: Option<Frame<'_>>,
        reck_left: u64,
        length: u64,
    ) -> Result<(u32, [f64; 2]), Failure> {
        self.reward_with_overwhelmed(
            model,
            state,
            action,
            effects,
            source,
            frame,
            reck_left,
            length,
            |_| 1.,
        )
    }

    /// The 445836 target mask includes Odyn's periodic source 385060.
    /// Evaluate its multiplier at each payment in thirds of a microsecond.
    pub fn reward_with_overwhelmed(
        self,
        model: &Model,
        state: State,
        action: Option<Action>,
        effects: &[Effect; 4],
        source: &Source,
        frame: Option<Frame<'_>>,
        reck_left: u64,
        length: u64,
        overwhelmed: impl Fn(u64) -> f64,
    ) -> Result<(u32, [f64; 2]), Failure> {
        let (next, offset, n) =
            self.interval(state.odyn, action == Some(Action::OdynsFury), length)?;
        if n == 0 {
            return Ok((next, [0.; 2]));
        }
        let law = TickLaw::new(model, state, action, effects);
        let mut amount = 0.;
        for j in 0..n {
            let t = offset + j * source.period;
            let tick = match frame {
                Some(f) => f.level(t).odyn.as_ref().ok_or(Error::Entry)?,
                None => source,
            };
            amount += law.amount(tick, t, reck_left) * overwhelmed(t);
        }
        Ok((next, [amount, n as f64]))
    }
}

impl super::Phases {
    pub(in crate::fury::rotation) fn apply_odyn_delays(&mut self) -> Result<(), Failure> {
        for model in [&mut self.down, &mut self.up]
            .into_iter()
            .chain(self.timed.iter_mut().flat_map(|m| [&mut m.down, &mut m.up]))
        {
            let model = std::sync::Arc::get_mut(model).ok_or(Error::Entry)?;
            let cast = model.odyn.as_mut().ok_or(Error::Entry)?;
            cast.offsets = cast.spell.delay_us;
        }
        Ok(())
    }
}

#[cfg(test)]
pub(in crate::fury::rotation) mod tests {
    use super::*;
    use crate::fury::{bloodbath::Bleed, rage::Rage};

    fn cast() -> Cast {
        Cast::new(
            Odyn {
                hits: [0.; 4],
                delay_us: [100_000, 200_000, 300_000, 400_000],
                bleed: Bleed {
                    duration_us: 4_000_000,
                    period_us: 1_000_000,
                    damage: [0.; 2],
                },
                cooldown_ms: 45_000,
                rage: Rage::default(),
            },
            1_500_000,
        )
        .unwrap()
    }

    pub(in crate::fury::rotation) fn prepared() -> super::super::Phases {
        use super::super::super::{Branch, Fury, Grid, Resolution, Weapon};
        use super::super::Phases;
        use crate::armor::Armor;
        let build = Fury::new(&[
            (112261, 1),
            (112265, 1),
            (112277, 1),
            (117400, 1),
            (117402, 1),
            (117404, 1),
            (112281, 1),
            (119139, 1),
            (112301, 1),
            (136735, 1),
        ])
        .unwrap();
        let weapon = Weapon {
            min: 300.,
            max: 420.,
            speed: 3.6,
            dps: 100.,
        };
        let prepare = build
            .model_factory(
                Branch::Thane,
                "pandaren",
                &[],
                false,
                [&weapon; 2],
                Armor::RAID_90.into(),
                Resolution {
                    rage: Grid::Exact,
                    weapon_bins: 24,
                },
                None,
            )
            .unwrap();
        Phases::timed(
            prepare(false, false, 0).unwrap(),
            prepare(false, true, 0).unwrap(),
            prepare(true, false, 0).unwrap(),
            prepare(true, true, 0).unwrap(),
            4000,
            build.recklessness_cooldown().unwrap(),
        )
        .unwrap()
    }

    #[test]
    fn first_target_and_execute_deadlines_persist_across_phase_decisions() {
        use super::super::super::Destinations;
        let phases = prepared();
        let base = &phases.down;
        let gcd = base.strikes.gcd_ms;
        let fresh = State {
            fresh_meat: true,
            ..Default::default()
        };
        for left in [0, 3_000_000] {
            let (m, expiry, storm) = phases.during(fresh, left);
            let row = m.row_expiring(fresh, None, expiry, Some(storm)).unwrap();
            assert!(row.iter().all(|e| !e.next.fresh_meat && e.next.enrage > 0));
            let stale = State::default();
            let row = m.row_expiring(stale, None, expiry, Some(storm)).unwrap();
            assert!(row.iter().any(|e| e.next.enrage == 0));
        }
        let waiting = State {
            fresh_meat: true,
            rage: Rage::from_points(40.).unwrap(),
            bt: 2 * gcd,
            debt: base.strikes.ready_debt + 2 * gcd,
            odyn: 100_000_000,
            ..Default::default()
        };
        let row = |s, execute_in: Option<u64>| {
            let (m, expiry, storm) = phases.during(s, 0);
            let mut rows = vec![];
            let (ms, _) = m
                .visit_expiring(
                    s,
                    None,
                    expiry,
                    Some(storm),
                    execute_in.map(|wake_in| super::super::super::Finite {
                        wake_in,
                        selected: None,
                        cold_locked: false,
                        hold: None,
                        hands: None,
                    }),
                    |_, _| Ok(None),
                    |_, _, _, _, _| Ok(std::ops::ControlFlow::Continue(None)),
                    Destinations::All(&mut rows),
                )
                .unwrap();
            (ms, rows)
        };
        let (ms, idle) = row(waiting, Some(500));
        assert_eq!(ms, 500);
        assert!(idle.iter().all(|e| e.next.fresh_meat));
        let mut proc = waiting;
        proc.sd.stacks = 1;
        assert_eq!(base.choose(proc).unwrap(), Some(Action::Execute));
        let (ms, edges) = row(proc, Some(gcd));
        assert_eq!(ms, gcd);
        assert!(edges
            .iter()
            .all(|e| e.next.sd.stacks == 0 && e.next.execute > 0));
        assert!(row(proc, None).1.iter().all(|e| e.next.execute == 0));
    }

    #[test]
    fn fractional_expiry_before_one_gcd_prioritizes_rampage_over_bloodbath() {
        let mut phases = prepared();
        let model = std::sync::Arc::get_mut(&mut phases.timed.as_mut().unwrap().down).unwrap();
        // A 4s refresh followed by ten GCD thirds leaves exactly one
        // third of a microsecond less than a full 923077 us GCD.
        model.strikes.gcd_us = 923_077;
        let mut s = State {
            enrage: model.strikes.gcd_us,
            rage: Rage::from_points(95.).unwrap(),
            ..Default::default()
        };
        assert_eq!(model.choose(s).unwrap(), Some(Action::Bloodbath));
        s.enrage_pad = 1;
        assert_eq!(model.choose(s).unwrap(), Some(Action::Rampage));
    }

    #[test]
    fn one_priority_slot_grants_once_and_updates_bleeds_at_the_tick() {
        use super::super::{Reserve, Reward};
        let phases = prepared();
        let base = &phases.down;
        let gcd = base.strikes.gcd_ms;
        let mut s = State {
            storm: Reserve(3_000_000),
            bt: 2 * gcd,
            debt: base.strikes.ready_debt + 2 * gcd,
            ..Default::default()
        };
        s.sd = base.sd.unwrap().row(s.sd, None, 15_000).unwrap()[0].next;
        let (model, expiry, storm) = phases.during(s, 3_000_000);
        let granted = model.odyn.unwrap().spell;
        assert_eq!(
            model.choose_in_window(s, expiry).unwrap(),
            Some(Action::OdynsFury)
        );
        // Raging Blow's replacement wins before Odyn. With no such
        // charge a still cooling Odyn cuts an idle interval at readiness.
        let available = State { debt: 0, ..s };
        assert_eq!(
            model.choose_in_window(available, expiry).unwrap(),
            Some(Action::CrushingBlow)
        );
        let waiting = State { odyn: 1, ..s };
        let wait = model
            .row_expiring(waiting, None, expiry, Some(storm))
            .unwrap();
        assert!(wait
            .iter()
            .all(|edge| edge.seconds == 0.5 && edge.next.odyn == 0));
        let row = model.row_expiring(s, None, expiry, Some(storm)).unwrap();
        let mut procs = 0.;
        for e in row {
            let v = |r: Reward| e.rewards[r as usize];
            assert_eq!(v(Reward::OdynCasts), 1.);
            assert_eq!(
                v(Reward::OdynDps),
                granted.hits.iter().sum::<f64>() * model.physical
            );
            assert_eq!(v(Reward::OdynTicks), 1.);
            assert_eq!(v(Reward::OdynDot), base.odyn.unwrap().spell.bleed.damage[1]);
            assert_eq!(v(Reward::OdynRage), 30.);
            assert_eq!(v(Reward::Generated), 30.);
            assert_eq!(v(Reward::LightningPerSecond), 0.);
            assert_eq!(v(Reward::SuddenDeathAttempts), 1.);
            assert_eq!(e.next.enrage, 2_500_000);
            assert_eq!(e.next.odyn, 130_500_000);
            assert_eq!(e.next.rage.points(), 30.);
            procs += e.probability * v(Reward::SuddenDeath);
        }
        assert!(procs > 0. && procs < 1.);
    }

    #[test]
    fn overwhelmed_changes_the_payment_only_at_its_tick() {
        let phases = prepared();
        let mut c = cast();
        c.spell.bleed.damage = [100.; 2];
        let source = Source::new([Some(c.spell.bleed); 4]).unwrap().unwrap();
        let mut effects = [Effect::default(); 4];
        effects[0].probability = 1.;
        let state = State {
            odyn: c.cooldown - 2_999_999,
            ..Default::default()
        };
        let length = 3_000_001;
        let plain = c
            .reward(
                &phases.down,
                state,
                None,
                &effects,
                &source,
                None,
                0,
                length,
            )
            .unwrap();
        let boosted = c
            .reward_with_overwhelmed(
                &phases.down,
                state,
                None,
                &effects,
                &source,
                None,
                0,
                length,
                |t| match t {
                    1 => 1.03,
                    3_000_001 => 1.,
                    _ => panic!("unexpected tick at {t}"),
                },
            )
            .unwrap();
        assert_eq!(plain.1, [200., 2.]);
        assert_eq!(boosted, (plain.0, [203., 2.]));
    }

    #[test]
    fn exact_endpoints_and_fractional_waits_preserve_all_four_ticks() {
        for lag in [0, 100_000] {
            let mut c = cast();
            c.offsets[0] = lag;
            for step in [750_001, 1_000_000, 1_234_567, 1_500_000] {
                let mut left = 0;
                let mut now = 0;
                let mut ticks = Vec::new();
                for d in [3, 1, 6, 2, 3].into_iter().cycle().take(100) {
                    let len = d * step;
                    let (next, t, n) = c.interval(left, now == 0, len).unwrap();
                    for i in 0..n {
                        let offset = t + 3_000_000 * i;
                        assert!((1..=len).contains(&offset));
                        ticks.push(now + offset);
                    }
                    now += len;
                    left = next;
                    assert_eq!(ticks.len() as u64 + c.pending(left), 4);
                    assert_eq!(left == 0, now >= 135_000_000);
                    if left == 0 {
                        break;
                    }
                    assert!(c.interval(left, true, len).is_err());
                }
                assert_eq!(ticks, [1, 2, 3, 4].map(|i| 3 * (lag + 1_000_000 * i)));
                assert_eq!(left, 0);
            }
        }
        assert_eq!(Cast::wait(1_500_000, 1_500_000, 1500), 500);
        assert_eq!(Cast::wait(1_500_001, 1_500_000, 1500), 1000);
    }
}
