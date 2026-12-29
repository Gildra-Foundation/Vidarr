//! Stack count affects reward terms only. Compile the attribute floors
//! for each count once. The action and successor law always uses the
//! original build (including its actual Rampage discounts and refunds).
pub(in crate::fury::rotation) mod clock;
use super::super::{Action, Arrivals, Effect};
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
        Self::with_minimum(base, prepare, base.up.strikes.gcd_us)
    }

    pub(in crate::fury::rotation) fn with_minimum(
        base: &Phases,
        prepare: &impl Fn(bool, bool, u8) -> Result<Model, Failure>,
        minimum_us: u64,
    ) -> Result<Self, Failure> {
        let cast = base.cast();
        let clock = Clock::new(minimum_us, cast.map_or(0, |c| c.berserk_stacks))?;
        if base.down.rampage_delay[0] != 0
            || base.down.rampage_delay[1..].iter().any(|&us| us <= 1000)
            || (!base.down.variable && (base.down.clap.is_some() || base.down.blast.is_some()))
            || base.down.conductive.is_some()
        {
            return Err(Error::Entry.into());
        }
        let limit = clock.levels();
        let mut levels = Vec::with_capacity(limit.into());
        for k in 1..=limit {
            // Build only the reachable buff combinations for this count.
            let down = prepare(false, false, k)?;
            let proc_ms = base.proc_us / 1000;
            let terms = match (base.up.avatar, cast) {
                (false, None) => Phases::without_avatar(down, None)?,
                (false, Some(c)) => {
                    Phases::without_avatar(down, Some((prepare(true, false, k)?, c)))?
                }
                (true, None) => Phases::new(down, prepare(false, true, k)?, proc_ms, 0)?,
                (true, Some(c)) => Phases::timed(
                    down,
                    prepare(false, true, k)?,
                    prepare(true, false, k)?,
                    prepare(true, true, k)?,
                    proc_ms,
                    c,
                )?,
            };
            if terms.proc_us != base.proc_us
                || terms.up.strikes.gcd_us != base.up.strikes.gcd_us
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

    pub(in crate::fury::rotation) fn level<'a>(
        &'a self,
        base: &'a Phases,
        count: u8,
    ) -> &'a Phases {
        match count {
            0 => base,
            n => &self.levels[usize::from(n) - 1],
        }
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
    pub(in crate::fury::rotation) fn shifted(self, offset: u64) -> Self {
        Self {
            window: self.window.shifted(offset),
            ..self
        }
    }

    pub(in crate::fury::rotation) fn level(self, offset: u64) -> &'a Phases {
        self.table.level(self.base, self.window.count(offset))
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
        let window = Impacts::from(self);
        let at = |us| window.at(s, reck_left, 3 * us);
        at(0).effects_at(s, action, at)
    }

    pub fn hit(
        self,
        s: State,
        action: Option<Action>,
        original: &Model,
        effects: &[Effect; 4],
        length: u64,
        hands: Option<Arrivals>,
    ) -> Result<Hit, Failure> {
        Impacts::from(self).hit(s, action, original, effects, length, hands)
    }
}

impl Phases {
    /// At a terminal boundary, credit all instantaneous effects and only
    /// the delayed impacts and auto damage earned through the cut. The
    /// decision precedes the cut. All offsets are thirds of a microsecond.
    pub(in crate::fury::rotation) fn prefix_hit(
        &self,
        s: State,
        action: Option<Action>,
        reck_left: u64,
        frame: Option<Frame<'_>>,
        length: u64,
        hands: Option<Arrivals>,
    ) -> Result<Hit, Failure> {
        if length == 0
            || length > 6 * self.up.strikes.gcd_us
            || self.down.clap.is_some()
            || self.down.blast.is_some()
            || self.down.conductive.is_some()
            || (reck_left > 0 && self.timed.is_none())
            || frame.is_some_and(|f| !std::ptr::eq(f.base, self))
        {
            return Err(Error::Entry.into());
        }
        let window = Impacts { base: self, frame };
        let at = |us| window.at(s, reck_left, 3 * us);
        let model = at(0);
        let effects = model.effects_through(s, action, at, |us| us <= length / 3)?;
        window.hit(s, action, model, &effects, length, hands)
    }
}

// Full stack-adjusted decisions and terminal prefixes share the same
// valuation. A build without Berserk has just the base level throughout.
#[derive(Clone, Copy)]
struct Impacts<'a> {
    base: &'a Phases,
    frame: Option<Frame<'a>>,
}

impl<'a> From<Frame<'a>> for Impacts<'a> {
    fn from(frame: Frame<'a>) -> Self {
        Self {
            base: frame.base,
            frame: Some(frame),
        }
    }
}

impl<'a> Impacts<'a> {
    fn level(self, offset: u64) -> &'a Phases {
        self.frame.map_or(self.base, |f| f.level(offset))
    }

    fn at(self, s: State, reck_left: u64, offset: u64) -> &'a Model {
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
        let changes = self
            .frame
            .into_iter()
            .flat_map(|f| f.window.changes(length));
        for offset in changes.chain(std::iter::once(length)) {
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
    fn hit(
        self,
        s: State,
        action: Option<Action>,
        original: &Model,
        effects: &[Effect; 4],
        length: u64,
        hands: Option<Arrivals>,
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
        let can_swing = if let Some(arrivals) = hands {
            arrivals.next() <= length
        } else {
            original
                .autos
                .can_swing(end, s.weapon_phase, original.weapon_bins)?
        };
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
            let cut = if hands.is_some() {
                e.enrage_thirds()
            } else {
                e.swing_enrage().min(end)
            };
            let swings = |avatar_left| {
                if let Some(arrivals) = hands {
                    // Recklessness affects white rage only. Use each hand's
                    // stack count at impact. At expiry the aura is gone.
                    Ok(arrivals.damage(length, cut, |t| {
                        let level = self.level(t);
                        if t < avatar_left {
                            &level.up.autos
                        } else {
                            &level.down.autos
                        }
                    }))
                } else {
                    self.swings(s, length, cut, avatar_left)
                }
            };
            if !matches!(last, Some((t, _, _)) if t == cut) {
                last = Some((cut, swings(s.storm.0.into())?, None));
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
                        let up = swings(if hands.is_some() { u64::MAX } else { length })?;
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
            (136735, 1),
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
                None,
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
    fn terminal_rampage_cuts_at_each_hand_before_and_after_aura_expiry() {
        let (base, table) = fixture(1);
        let delays = base.up.rampage_delay.map(|us| us * 3);
        let s = State {
            rage: Rage::from_points(100.).unwrap(),
            storm: super::super::Reserve(delays[1] as u32),
            ..Default::default()
        };
        let action = Some(Action::Rampage);
        let reck = delays[2];
        let stacks = table.frame(&base, Mark::default(), false, action).unwrap();
        for frame in [None, Some(stacks)] {
            // The first hit precedes the delayed stack. Avatar expires
            // exactly at hit two and Recklessness exactly at hit three.
            let after = frame.map_or(&base, |_| &table.levels[0]);
            // The final two hands land together at 900ms.
            assert_eq!(delays[2], delays[3]);
            let hits = [
                base.timed.as_ref().unwrap().up.rampage.damage[0],
                after.timed.as_ref().unwrap().down.rampage.damage[1],
                after.down.rampage.damage[2] + after.down.rampage.damage[3],
            ];
            let mut paid = 0.;
            for (offset, amount) in delays.into_iter().zip(hits) {
                let direct = |length| {
                    base.prefix_hit(s, action, reck, frame, length, None)
                        .unwrap()
                        .direct
                };
                if offset > 0 {
                    close(direct(offset - 1), paid * base.up.physical);
                }
                paid += amount;
                close(direct(offset.max(1)), paid * base.up.physical);
            }
        }
        assert!(base.prefix_hit(s, action, reck, None, 0, None).is_err());
    }

    #[test]
    fn terminal_odyn_credits_immediate_hands_or_only_landed_delayed_hands() {
        let (mut base, mut table) = fixture(24);
        let action = Some(Action::OdynsFury);
        let s = State::default();
        let hits = base.down.odyn.unwrap().spell.hits;
        let first = base.prefix_hit(s, action, 0, None, 1, None).unwrap();
        close(first.direct, hits.iter().sum::<f64>() * base.down.physical);
        assert_eq!((first.lightning, first.autos), (0., 0.));
        base.apply_odyn_delays().unwrap();
        table.apply_odyn_delays().unwrap();
        let frame = table.frame(&base, Mark::default(), true, action).unwrap();
        let delays = base.down.odyn.unwrap().offsets.map(|us| 3 * us);
        let reck = 3 * base.up.strikes.gcd_us;
        let hits = table.levels[2]
            .timed
            .as_ref()
            .unwrap()
            .down
            .odyn
            .unwrap()
            .spell
            .hits;
        let mut paid = 0.;
        for (i, offset) in delays.into_iter().enumerate() {
            let direct = |length| {
                base.prefix_hit(s, action, reck, Some(frame), length, None)
                    .unwrap()
                    .direct
            };
            close(direct(offset - 1), paid * base.down.physical);
            paid += hits[i];
            close(direct(offset), paid * base.down.physical);
        }
    }

    #[test]
    fn partial_wait_uses_the_same_swing_phase_through_two_expirations() {
        let (base, _) = fixture(24);
        let s = State {
            weapon_phase: 23,
            enrage: 100_000,
            storm: super::super::Reserve(3 * 50_000),
            ..Default::default()
        };
        let value =
            |m: &Model, start, end, up| m.autos.damage_between(start, end, up, 23, 24).unwrap();
        let hit = base
            .prefix_hit(s, None, 0, None, 3 * 120_000, None)
            .unwrap();
        let expected = value(&base.up, 0, 50_000, true)
            + value(&base.down, 50_000, 100_000, true)
            + value(&base.down, 100_000, 120_000, false);
        assert!(expected > 0.);
        close(hit.autos, expected * base.down.physical);
        assert_eq!((hit.lightning, hit.direct), (0., 0.));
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
                            .hit(s, action, base.during(s, reck).0, &effects, 3 * unit, None)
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
                        // Both the bare table and the active stack path
                        // must match integration over all successor edges.
                        for (source, frame) in [(fixed, None), (&base, Some(w))] {
                            let full = source
                                .prefix_hit(s, action, reck, frame, 3 * unit, None)
                                .unwrap();
                            close(full.direct, hit.direct);
                            close(full.lightning, hit.lightning);
                            close(full.autos, hit.autos);
                        }
                    }
                }
            }
        }
    }
}
