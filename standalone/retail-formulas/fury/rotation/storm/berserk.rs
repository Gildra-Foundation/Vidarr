//! Stack count affects reward terms only. Compile the attribute floors
//! for each count once. The action and successor law always uses the
//! original build (including its actual Rampage discounts and refunds).
pub(in crate::fury::rotation) mod clock;
use super::super::{Action, Effect};
use super::{wounds, Failure, Model, Phases, State};
use crate::Error;
use clock::{Clock, Mark, Window};

pub(in crate::fury::rotation) struct Table {
    pub clock: Clock,
    // Level zero is owned by the original transition model.
    levels: Vec<Phases>,
}

#[derive(Clone, Copy)]
pub(in crate::fury::rotation) struct Frame<'a> {
    base: &'a Phases,
    table: &'a Table,
    pub window: Window,
}

pub(in crate::fury::rotation) struct Hit {
    pub direct: f64,
    pub lightning: f64,
    pub autos: f64,
}

impl Table {
    pub fn new(
        base: &Phases,
        prepare: &impl Fn(bool, bool, u8) -> Result<Model, Failure>,
    ) -> Result<Self, Failure> {
        let cast = base.cast().ok_or(Error::Entry)?;
        let clock = Clock::new(base.up.strikes.gcd_us, cast.berserk_stacks)?;
        if base.down.rampage_delay[0] != 0
            || base.down.rampage_delay[1..].iter().any(|&us| us <= 1000)
            || base.down.clap.is_some()
            || base.down.blast.is_some()
            || base.down.conductive.is_some()
        {
            return Err(Error::Entry.into());
        }
        let limit = clock.levels();
        let mut levels = Vec::with_capacity(limit.into());
        for k in 1..=limit {
            let terms = Phases::timed(
                prepare(false, false, k)?,
                prepare(false, true, k)?,
                prepare(true, false, k)?,
                prepare(true, true, k)?,
                base.proc_us / 1000,
                cast,
            )?;
            if terms.up.strikes.gcd_us != base.up.strikes.gcd_us
                || terms.wounds.is_some() != base.wounds.is_some()
                || terms.odyn.is_some() != base.odyn.is_some()
                || terms
                    .bolts()
                    .zip(base.bolts())
                    .any(|(a, b)| super::super::variants::bolt_damage(a, b).is_err())
            {
                return Err(Error::Entry.into());
            }
            levels.push(terms);
        }
        Ok(Self { clock, levels })
    }

    pub fn frame<'a>(
        &'a self,
        base: &'a Phases,
        mark: Mark,
        first: bool,
        action: Option<Action>,
    ) -> Result<Frame<'a>, Failure> {
        let window = self
            .clock
            .interval(mark, first, action == Some(Action::Rampage))?;
        Ok(Frame {
            base,
            table: self,
            window,
        })
    }

    pub fn apply_odyn_delays(&mut self) -> Result<(), Failure> {
        self.levels
            .iter_mut()
            .try_for_each(Phases::apply_odyn_delays)
    }

    pub fn bolts(&self) -> impl Iterator<Item = super::super::LightningStrike> + '_ {
        self.levels.iter().flat_map(Phases::bolts)
    }
}

impl<'a> Frame<'a> {
    pub(super) fn level(self, offset: u64) -> &'a Phases {
        match self.window.count(offset) {
            0 => self.base,
            n => &self.table.levels[usize::from(n) - 1],
        }
    }

    pub fn active(self) -> bool {
        self.window.granted > 0 || self.window.count(0) > 0
    }

    pub fn periodic(self, offset: u64) -> &'a wounds::storm::Terms {
        self.level(offset)
            .wounds
            .as_ref()
            .expect("stack table checked against base terms")
    }

    pub fn effects(
        self,
        s: State,
        action: Option<Action>,
        reck_left: u64,
    ) -> Result<[Effect; 4], Failure> {
        let at = |us: u64| {
            let offset = 3 * us;
            let level = self.level(offset);
            let avatar = u64::from(s.storm.0) > offset;
            if reck_left > offset {
                let t = level.timed.as_ref().expect("manual Recklessness");
                if avatar {
                    &t.up
                } else {
                    &t.down
                }
            } else if avatar {
                &level.up
            } else {
                &level.down
            }
        };
        at(0).effects_at(s, action, at)
    }

    // Recklessness changes rage from swings but not their damage. Resolve
    // swing phase only once in the base row. Integrate the same initial
    // phase over all cuts in stack count, Enrage and Avatar. The phase
    // uses nearest microseconds, as in WeaponWindow::split_buffs.
    fn swings(
        self,
        s: State,
        length: u64,
        enrage_us: u64,
        avatar_left: u64,
    ) -> Result<f64, Failure> {
        let mut left = 0;
        let mut damage = 0.;
        let mut level = self.level(0);
        let avatar_us = (avatar_left + 1) / 3;
        for offset in self.window.changes(length).chain(std::iter::once(length)) {
            let right = (offset + 1) / 3;
            while left < right {
                let avatar = left < avatar_us;
                let enraged = left < enrage_us;
                let m = if avatar { &level.up } else { &level.down };
                let mut end = right;
                if avatar {
                    end = end.min(avatar_us);
                }
                if enraged {
                    end = end.min(enrage_us);
                }
                damage +=
                    m.autos
                        .damage_between(left, end, enraged, s.weapon_phase, m.weapon_bins)?;
                left = end;
            }
            if offset < length {
                level = self.level(offset);
            }
        }
        Ok(damage)
    }

    /// The new Avatar reserve begins after the parent and its bolt.
    /// Marginalize it only for swings in the following holding interval.
    pub fn hit(
        self,
        s: State,
        action: Option<Action>,
        original: &Model,
        effects: &[Effect; 4],
        length: u64,
    ) -> Result<Hit, Failure> {
        let factor = if s.power.count > 0
            && matches!(action, Some(Action::Bloodthirst | Action::Bloodbath))
        {
            original.power.ok_or(Error::Entry)?.direct_multiplier
        } else {
            1.
        };
        let q = original.lightning[usize::from(s.enrage > 0)].avatar_chance;
        let mut hit = Hit {
            direct: 0.,
            lightning: 0.,
            autos: 0.,
        };
        let end = (length + 1) / 3;
        let can_swing = original
            .autos
            .can_swing(end, s.weapon_phase, original.weapon_bins)?;
        let mut last = None;
        for e in effects.iter().filter(|e| e.probability > 0.) {
            let p = e.probability;
            hit.direct += p * e.damage * factor;
            hit.lightning += p * e.lightning_damage;
            if !can_swing {
                continue;
            }
            // Outcomes often differ in their bolt count or crit flag but
            // share the same two intervals for auto damage. Keep the
            // probability accumulation order and integrate each cut once.
            let cut = e.swing_enrage().min(end);
            if !matches!(last, Some((t, _, _)) if t == cut) {
                last = Some((cut, self.swings(s, length, cut, s.storm.0.into())?, None));
            }
            let (_, normal, started) = last.as_mut().unwrap();
            let normal = *normal;
            let start = match e.bolts {
                0 => 0.,
                1 => q,
                2 => q * (2. - q),
                _ => return Err(Error::Entry.into()),
            };
            let adjusted = if start > 0. {
                let up = match *started {
                    Some(up) => up,
                    None => {
                        let up = self.swings(s, length, cut, length)?;
                        *started = Some(up);
                        up
                    }
                };
                normal + start * (up - normal)
            } else {
                normal
            };
            hit.autos += p * adjusted;
        }
        hit.direct *= original.physical;
        hit.autos *= original.physical;
        Ok(hit)
    }
}

#[cfg(test)]
mod tests {
    use super::super::super::{Branch, Fury, Grid, Rage, Resolution, Reward, Target, Weapon};
    use super::*;
    use crate::armor::Armor;

    fn fixture(bins: u8) -> (Phases, Table) {
        let weapon = Weapon {
            min: 300.,
            max: 420.,
            speed: 3.6,
            dps: 100.,
        };
        let build = Fury::new(&[
            (112261, 1),
            (112265, 1),
            (112277, 1),
            (112281, 1),
            (119139, 1),
            (117400, 1),
            (117402, 1),
            (117404, 1),
            (137004, 1),
            (137003, 2),
            (137002, 1),
            (136451, 1),
        ])
        .unwrap();
        let prepare = build
            .model_factory(
                Branch::Thane,
                "pandaren",
                &[],
                false,
                [&weapon; 2],
                Target {
                    armor: Armor::RAID_90,
                    health_pct: 15.,
                },
                Resolution {
                    rage: Grid::Five,
                    weapon_bins: bins,
                },
                None,
            )
            .unwrap();
        let base = Phases::timed(
            prepare(false, false, 0).unwrap(),
            prepare(false, true, 0).unwrap(),
            prepare(true, false, 0).unwrap(),
            prepare(true, true, 0).unwrap(),
            4000,
            build.recklessness_cooldown().unwrap(),
        )
        .unwrap();
        let table = Table::new(&base, &prepare).unwrap();
        (base, table)
    }

    fn close(x: f64, y: f64) {
        assert!((x - y).abs() <= 1e-10 * x.abs().max(1.), "{x} {y}");
    }

    #[test]
    fn rampage_uses_the_stack_at_each_hit_across_both_expirations() {
        let (base, t) = fixture(1);
        let after = &t.levels[0];
        let delays = base.up.rampage_delay;
        let s = State {
            rage: Rage::from_points(100.).unwrap(),
            storm: super::super::Reserve((3 * delays[1]) as u32),
            ..Default::default()
        };
        let action = Some(Action::Rampage);
        let w = t.frame(&base, Mark::default(), false, action).unwrap();
        let reck = 3 * delays[2];
        let effects = w.effects(s, action, reck).unwrap();
        let hit = w
            .hit(
                s,
                action,
                base.during(s, reck).0,
                &effects,
                3 * base.up.strikes.gcd_us,
            )
            .unwrap();
        let want = base.timed.as_ref().unwrap().up.rampage.damage[0]
            + after.timed.as_ref().unwrap().down.rampage.damage[1]
            + after.down.rampage.damage[2]
            + after.down.rampage.damage[3];
        close(hit.direct, want * base.up.physical);
        assert!(
            hit.direct
                > base
                    .timed
                    .as_ref()
                    .unwrap()
                    .up
                    .effects_at(s, action, |us| {
                        if us < delays[1] {
                            &base.timed.as_ref().unwrap().up
                        } else if us < delays[2] {
                            &base.timed.as_ref().unwrap().down
                        } else {
                            &base.down
                        }
                    })
                    .unwrap()[0]
                    .damage
                    * base.up.physical
        );
        let manual = t.frame(&base, Mark::default(), true, action).unwrap();
        assert_eq!(manual.window.granted, 3);
        assert_eq!(delays.map(|us| manual.window.count(3 * us)), [3; 4]);
    }

    #[test]
    fn fixed_manual_packet_matches_full_rows_for_power_bolts_and_partial_weapon_phases() {
        for bins in [1, 24] {
            let (base, t) = fixture(bins);
            let fixed = &t.levels[2];
            let unit = base.up.strikes.gcd_us;
            for bt in [0, base.up.strikes.gcd_ms] {
                for avatar in [0, 1, 1_499_999, 4_000_000] {
                    for phase in 0..bins {
                        let mut s = State {
                            bt,
                            enrage: unit / 2,
                            weapon_phase: phase,
                            storm: super::super::Reserve(avatar),
                            ..Default::default()
                        };
                        s.power.count = 2;
                        let reck = 2 * unit;
                        let (m, expiry, window) = fixed.during(s, reck);
                        let action = m.choose_in_window(s, expiry).unwrap();
                        let w = t.frame(&base, Mark::default(), true, action).unwrap();
                        let effects = w.effects(s, action, reck).unwrap();
                        let hit = w
                            .hit(s, action, base.during(s, reck).0, &effects, 3 * unit)
                            .unwrap();
                        let rows = m.row_expiring(s, None, expiry, Some(window)).unwrap();
                        let expected = |r: Reward| {
                            rows.iter()
                                .map(|e| e.probability * e.rewards[r as usize])
                                .sum::<f64>()
                        };
                        close(
                            hit.direct,
                            expected(Reward::BloodbathDps) + expected(Reward::CrushingBlowDps),
                        );
                        close(hit.lightning, expected(Reward::LightningDps));
                        close(hit.autos, expected(Reward::WeaponDps));
                    }
                }
            }
        }
    }
}
