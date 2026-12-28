//! A Bladestorm is a bounded set of rewards on the ordinary decision clock.
//! Only Unhinged adds PRD contacts to this row. All times below are
//! thirds of a microsecond unless the name specifies a different unit.
mod unhinged;
use super::{super::Cursor, Action, Candidate, Error, Failure, Reward, Slayer, Split};
use crate::{
    critical::CriticalDamage,
    fury::{
        bladestorm::{Bladestorm, BladestormState},
        equipped::Precombat,
        rage::Rage,
        rotation::storm::berserk::Frame,
        storm_bolt::StormBolt,
    },
    spell, Lifetime,
};

const LOCK: u8 = 8; // 4 hasted seconds / 1.5 hasted seconds per GCD

pub(super) struct Cast {
    pub(super) hit: [Bladestorm; 2],
    pub(super) bolt: Option<[StormBolt; 2]>,
}

impl Cast {
    pub(super) fn prepare(
        c: &Candidate<'_>,
        stats: &Precombat,
        crit: CriticalDamage,
        recklessness: bool,
    ) -> Result<Option<Self>, Error> {
        let b = c.build;
        if b.entry(112284).is_none() {
            return Ok(None);
        }
        let dps = c.weapons.map(|w| w.dps);
        let hit = |enraged| {
            b.bladestorm_base(
                stats,
                dps,
                crit,
                BladestormState {
                    enraged,
                    recklessness,
                    overwhelmed: 0,
                },
            )
        };
        let bolt = |up| b.storm_bolt(c.race, stats, dps, recklessness, up);
        Ok(Some(Self {
            hit: [hit(false)?, hit(true)?],
            bolt: if b.entry(112198).is_some() && b.entry(117417).is_some() {
                let plain = bolt(false)?;
                if !plain.during_bladestorm || plain.gcd_ms != 1500 {
                    return Err(Error::Entry);
                }
                Some([plain, bolt(true)?])
            } else {
                None
            },
        }))
    }
}

#[derive(Default, Clone, Copy)]
pub(super) struct Rules {
    pub(super) lifetime: u64,
    pub(super) per_stack: f64,
    pub(super) cap: u8,
    pub(super) reduction: u64,
    pub(super) grants: u8,
}

impl Rules {
    pub(super) fn prepare(
        c: &Candidate<'_>,
        cast: Option<&Cast>,
        unit: u64,
    ) -> Result<Self, Error> {
        let b = c.build;
        if let Some(t) = cast {
            let hit = t.hit[0];
            for k in 0..=hit.demise_cap {
                let schedule = hit.schedule(k)?;
                // Guard the lattice approximation. Haste at the GCD floor
                // can decouple real tick spacing from a third of a GCD.
                if (3 * schedule.duration_us).abs_diff(8 * unit) > 3 * 8_000 || schedule.ticks > 8 {
                    return Err(Error::Stats);
                }
            }
        }
        if b.entry(117407).is_none() && b.entry(117417).is_none() {
            return Ok(Self::default());
        }
        let aura = spell(445836).ok_or(Error::Entry)?;
        let Some(Lifetime::Finite(ms)) = aura.timing.duration else {
            return Err(Error::Entry);
        };
        let factor = aura
            .effects()
            .find(|e| e.effect.index == 1)
            .ok_or(Error::Entry)?
            .raw()
            / 100.;
        let cap = u8::try_from(aura.max_stacks.ok_or(Error::Entry)?).map_err(|_| Error::Entry)?;
        Ok(Self {
            lifetime: 3000 * ms,
            per_stack: factor,
            cap,
            reduction: (b.raw(117417, 1) * 3e6) as u64,
            grants: b.raw(117417, 2) as u8,
        })
    }
}

#[derive(Clone, Copy, Default, PartialEq, Eq, PartialOrd, Ord, Debug)]
struct Aura {
    left: u64,
    stacks: u8,
}

impl Aura {
    fn after(self, t: u64) -> Self {
        if self.left <= t {
            Self::default()
        } else {
            Self {
                left: self.left - t,
                ..self
            }
        }
    }
    fn add(&mut self, n: u8, cap: u8, lifetime: u64) {
        if n > 0 && cap > 0 {
            self.stacks = (self.stacks + n).min(cap);
            self.left = lifetime;
        }
    }
}

#[derive(Clone, Copy, Default, PartialEq, Eq, PartialOrd, Ord, Debug)]
pub struct Spin {
    pub cooldown: u64,
    bolt: u64,
    demise: Aura,
    target: Aura,
    // At most two interior decisions in the usual 3+3+2 lock.
    degree: u8,
    odd: bool,
    next_tick: u64,
    end: u64,
}

impl Spin {
    pub fn active(self) -> bool {
        self.degree != 0
    }
    fn after(mut self, t: u64) -> Self {
        self.cooldown = self.cooldown.saturating_sub(t);
        self.bolt = self.bolt.saturating_sub(t);
        self.demise = self.demise.after(t);
        self.target = self.target.after(t);
        self
    }
}

#[derive(Clone, Copy, Default)]
struct Tick {
    odd: bool,
    at: u64,
    before: u8,
    after: u8,
}

/// Two possible clocks on Execute, selected by its existing consumption
/// edge. Both can contribute to the mean of a pending periodic reward.
#[derive(Default)]
pub struct Window {
    rules: Rules,
    prior: Aura,
    granted: Aura,
    ticks: [Tick; 4],
    refreshes: bool,
    n: usize,
    pub hold: Option<(u64, Rage)>,
    pub next: Spin,
    pub consumed: Spin,
    saved: u64,
    locked: u64,
    pub terminal: u64,
    uptime: u64,
    granted_uptime: u64,
}

impl Window {
    fn factor(&self, n: u8) -> f64 {
        1. + self.rules.per_stack * f64::from(n)
    }

    pub fn direct(&self) -> (u64, f64) {
        (
            self.prior.left,
            self.rules.per_stack * f64::from(self.prior.stacks),
        )
    }

    pub fn periodic(&self, at: u64, p: f64) -> f64 {
        // Without Overwhelming Blades a pre-existing Execute debuff
        // can expire between two pairs. Only an actual application
        // guarantees that the target stays marked through this interval.
        if self.refreshes {
            for t in self.ticks[..self.n].iter().rev() {
                if at >= t.at {
                    return self.factor(t.after);
                }
            }
        }
        let base = self.prior.after(at).stacks;
        let extra = i16::from(self.granted.after(at).stacks) - i16::from(base);
        self.factor(base) + self.rules.per_stack * f64::from(extra) * p
    }

    pub fn observe(&self, r: &mut Reward, p: f64) {
        r.blade_cdr_seconds = self.saved as f64 * p / 3e6;
        r.overwhelmed_seconds =
            (self.uptime as f64 + (self.granted_uptime as f64 - self.uptime as f64) * p) / 3e6;
    }
}

impl Slayer {
    fn cast(&self) -> Option<&Cast> {
        self.levels[0].blade.as_ref()
    }
    pub fn cooldown(&self, spin: Spin) -> Option<u64> {
        self.cast().map(|_| spin.cooldown)
    }

    pub fn locked(&self, c: &Cursor, start: bool) -> Result<[Split; 2], Failure> {
        let mut action = None;
        let mut degrees = 3;
        if start {
            action = Some(Action::Bladestorm);
        } else {
            let bolt = self.cast().ok_or(Error::Entry)?.bolt.is_some();
            if bolt && c.spin.bolt == 0 {
                action = Some(Action::StormBolt);
            } else {
                degrees = degrees.min(u64::from(LOCK - c.spin.degree));
                if bolt {
                    degrees = degrees.min(c.spin.bolt.div_ceil(self.unit));
                }
            }
        }
        Ok([Split {
            action,
            degrees,
            // The Unhinged contraction advances these same clocks across
            // contacts. Do not compute a second, unused idle destination.
            next: if self.unhinged {
                c.tracker
            } else {
                c.tracker.idle(degrees, self.unit)?
            },
            ..Split::default()
        }; 2])
    }

    pub fn window(&self, c: &Cursor, split: Split, remaining: u64) -> Result<Window, Failure> {
        let mut spin = c.spin;
        let rules = self.rules;
        let mut w = Window {
            rules,
            prior: spin.target,
            granted: spin.target,
            ..Window::default()
        };
        let mut duration = split.degrees * self.unit;
        let mut length = duration.min(remaining);
        let mut last = 0;
        if spin.active() || split.action == Some(Action::Bladestorm) {
            let table = self.cast().ok_or(Error::Entry)?;
            let hit = table.hit[0];
            w.refreshes = hit.overwhelmed_after > 0;
            if !spin.active() {
                let schedule = hit.schedule(spin.demise.stacks)?;
                spin.cooldown = hit.cooldown_ms * 3000;
                spin.end = schedule.duration_us * 3;
            }
            if split.action == Some(Action::StormBolt) {
                spin.bolt = table.bolt.ok_or(Error::Entry)?[0].cooldown_ms * 3000;
            }
            // The hasted spell period is rounded separately from the GCD.
            // Always cut a terminal window at the true spell deadline. For
            // a continuing rotation the next action stays on the lattice.
            let final_step = split.degrees >= u64::from(LOCK - spin.degree);
            w.locked = spin.end.min(if final_step { remaining } else { length });
            if final_step && duration < spin.end {
                if remaining <= spin.end {
                    w.terminal = remaining;
                    duration = duration.max(remaining);
                    length = remaining;
                } else {
                    spin.end = duration;
                    spin.next_tick = spin.next_tick.min(duration);
                }
            }
            let mut rage = 0;
            // Each pair lands once, even on a boundary shared with the
            // next action. No rage spender can interrupt this interval.
            while spin.next_tick <= length {
                let at = spin.next_tick;
                let mut target = spin.target.after(at - last);
                w.uptime += (at - last).min(spin.target.left);
                let before = target.stacks;
                target.add(hit.overwhelmed_after, rules.cap, rules.lifetime);
                spin.target = target;
                *w.ticks.get_mut(w.n).ok_or(Error::Entry)? = Tick {
                    odd: spin.odd,
                    at,
                    before,
                    after: target.stacks,
                };
                spin.odd = self.unhinged && !spin.odd;
                w.n += 1;
                last = at;
                let term = self.levels[usize::from(c.reck > at)]
                    .blade
                    .as_ref()
                    .ok_or(Error::Entry)?;
                rage += term.hit[0].rage.units();
                if at == spin.end {
                    spin.demise = Aura::default();
                    spin.degree = 0;
                    spin.odd = false;
                    spin.next_tick = 0;
                    spin.end = 0;
                    break;
                }
                let period = hit.schedule(spin.demise.after(at).stacks)?.period_us;
                spin.next_tick = (at + 3 * period).min(spin.end);
            }
            if spin.end > 0 && length == duration {
                spin.next_tick -= duration;
                spin.end -= duration;
                spin.degree += split.degrees as u8;
            }
            w.hold = Some((split.degrees * 500, Rage::from_units(rage)));
        }
        w.uptime += spin.target.left.min(length - last);
        w.granted_uptime = w.uptime;
        let target = spin.target.after(duration - last);
        w.next = spin.after(duration);
        w.next.target = target;
        w.consumed = w.next;
        if split.action == Some(Action::Execute) {
            if let Some(t) = self.cast() {
                let hit = t.hit[0];
                spin.demise
                    .add(1, hit.demise_cap, hit.demise_duration_ms * 3000);
            }
            // sc_warrior.cpp:4546–4565. Both Execute hands land before
            // these grants. An immediate Dominance proc counts here.
            let k = (c.tracker.count() + u8::from(split.proc)).min(5);
            w.saved = spin.cooldown.min(rules.reduction * u64::from(k));
            spin.cooldown -= w.saved;
            // The Reap hand reads the prior debuff. Only the consumed
            // branch gets both subsequent grants (M70:1858,4554–4563).
            let reap = self.levels[0].reap.map_or(0, |r| r[0].add);
            spin.target
                .add(reap + k * rules.grants, rules.cap, rules.lifetime);
            w.granted = spin.target;
            w.granted_uptime = length.min(spin.target.left);
            w.consumed = spin.after(duration);
        }
        Ok(w)
    }

    pub fn hits(
        &self,
        c: &Cursor,
        split: Split,
        w: &Window,
        frame: Option<Frame<'_>>,
        physical: f64,
        length: u64,
        r: &mut Reward,
    ) -> Result<(), Failure> {
        let Some((_, rage)) = w.hold else {
            return Ok(());
        };
        let at = |t: u64| {
            let level = frame.map_or(0, |f| f.window.count(t));
            self.levels[2 * usize::from(level) + usize::from(c.reck > t)]
                .blade
                .as_ref()
                .ok_or(Error::Entry)
        };
        if split.action == Some(Action::Bladestorm) {
            r.bladestorm_casts = 1.;
            r.demise_stacks_spent = f64::from(c.spin.demise.stacks);
        }
        if split.action == Some(Action::StormBolt) {
            let bolt = at(0)?.bolt.ok_or(Error::Entry)?[usize::from(c.s.enrage > 0)];
            r.bolt_casts = 1.;
            if 3 * bolt.travel_us <= length {
                r.bolt = bolt.with_overwhelmed(w.prior.stacks)? * physical;
            }
        }
        r.bladestorm_ticks = w.n as f64;
        r.bladestorm_rage = rage.points();
        r.locked_seconds = w.locked as f64 / 3e6;
        if !self.unhinged {
            for tick in &w.ticks[..w.n] {
                r.bladestorm +=
                    physical * w.pair(tick, at(tick.at)?, c.s.enrage_thirds() > tick.at);
            }
        }
        Ok(())
    }
}

impl Window {
    fn pair(&self, tick: &Tick, cast: &Cast, up: bool) -> f64 {
        let hit = cast.hit[usize::from(up)];
        // Remove the baked-in OH multiplier before applying actual stacks.
        hit.damage[0] * self.factor(tick.before)
            + hit.damage[1] * self.factor(tick.after) / self.factor(hit.overwhelmed_after)
    }
}

#[cfg(test)]
mod tests {
    use super::super::super::Horizon;
    use super::super::tests::{build, model};
    use super::*;

    fn prepared() -> Horizon {
        model(&build(&[
            112284, 112281, 112301, 117385, 117417, 117407, 112198, 118850,
        ]))
    }

    #[test]
    fn lock_preserves_swing_phase_and_only_bolt_holds_a_second_gcd() {
        let m = prepared();
        let mut c = m.initial(Rage::default());
        let clock = m.clock(15_000_000).unwrap();
        let mut total = Reward::default();
        for (i, elapsed) in [3, 6, 8].into_iter().enumerate() {
            let (r, last) = m.row(&mut c, clock, Some(0.5), &mut vec![]).unwrap();
            assert!(!last);
            assert_eq!(r.bladestorm_casts, f64::from(i == 0));
            assert_eq!(r.bolt_casts, f64::from(i == 1));
            assert_eq!(r.slayer_hits, 0.);
            assert_eq!(c.elapsed, elapsed * m.unit);
            assert_eq!(c.spin.active(), i != 2);
            assert_eq!(c.spin.cooldown, 270_000_000 - c.elapsed);
            total.bladestorm_ticks += r.bladestorm_ticks;
            total.bladestorm_rage += r.bladestorm_rage;
            total.damage += r.damage;
            total.bladestorm += r.bladestorm;
            total.bolt += r.bolt;
        }
        assert_eq!(total.bladestorm_ticks, 5.);
        assert_eq!(total.bladestorm_rage, 37.5);
        assert!(c.s.rage.points() > total.bladestorm_rage);
        assert!(total.damage > total.bladestorm + total.bolt && total.bolt > 0.);
        assert_eq!(c.spin.bolt, 81_000_000 - 5 * m.unit);
        assert_eq!(c.spin.target.stacks, 5);
    }

    #[test]
    fn clipped_pairs_and_bolt_impact_use_their_own_boundaries() {
        let m = prepared();
        let law = m.slayer.as_ref().unwrap();
        let cast = law.cast().unwrap();
        let delay = cast.bolt.unwrap()[0].travel_us;
        let mut c = m.initial(Rage::default());
        let cut = |mut c: Cursor, duration| {
            m.row(&mut c, m.clock(duration).unwrap(), Some(0.5), &mut vec![])
                .unwrap()
                .0
        };
        let period = cast.hit[0].schedule(0).unwrap().period_us;
        assert_eq!(cut(c, period - 1).bladestorm_ticks, 1.);
        assert_eq!(cut(c, period).bladestorm_ticks, 2.);
        m.row(&mut c, m.clock(15_000_000).unwrap(), Some(0.5), &mut vec![])
            .unwrap();
        assert_eq!(cut(c, m.unit + delay - 1).bolt, 0.);
        assert!(cut(c, m.unit + delay).bolt > 0.);
        assert_eq!(cut(c, m.unit + delay - 1).bolt_casts, 1.);
    }

    #[test]
    fn only_a_consuming_execute_credits_the_immediate_stack_and_cuts_the_cooldown() {
        let m = prepared();
        let law = m.slayer.as_ref().unwrap();
        let mut c = m.initial(Rage::default());
        c.spin.cooldown = 90_000_000;
        c.tracker = law.split(c.tracker, Action::Bloodthirst).unwrap()[1].next;
        let [miss, hit] = law.split(c.tracker, Action::Execute).unwrap();
        for (split, k) in [(miss, 1), (hit, 2)] {
            let w = law.window(&c, split, 8 * m.unit).unwrap();
            assert_eq!(w.next.demise.stacks, 0);
            assert_eq!(w.next.cooldown, 90_000_000 - 3 * m.unit);
            assert_eq!(w.next.target.stacks, 0);
            assert_eq!(w.consumed.demise.stacks, 1);
            assert_eq!(w.consumed.target.stacks, k);
            assert_eq!(
                w.consumed.cooldown,
                w.next.cooldown - 15_000_000 * u64::from(k)
            );
            assert_eq!(w.periodic(1, 0.5), 1. + 0.005 * f64::from(k));
            assert_eq!(w.direct().1, 0.);
        }
    }

    #[test]
    fn only_a_consuming_execute_pays_reap_before_both_target_grants() {
        let m = model(&build(&[112301, 117385, 117406, 117407, 117417]));
        let law = m.slayer.as_ref().unwrap();
        let mut c = m.initial(Rage::from_points(60.).unwrap());
        c.spin.target = Aura {
            left: 60_000_000,
            stacks: 1,
        };
        for _ in 0..2 {
            c.tracker = law.split(c.tracker, Action::Bloodthirst).unwrap()[1].next;
        }
        let [miss, hit] = law.split(c.tracker, Action::Execute).unwrap();
        assert!(hit.delay.is_some());
        // At opening there is no natural RPPM gap. Only the third Strike
        // can grant a charge on this same Execute.
        for (split, consume) in [(miss, false), (hit, true)] {
            let mut cursor = c;
            let mut edges = Vec::new();
            let (r, terminal, (_, on_consume)) = m
                .resolve(
                    &mut cursor,
                    m.clock(20_000_000).unwrap(),
                    None,
                    &mut edges,
                    false,
                    split,
                )
                .unwrap();
            assert!(!terminal);
            assert!(edges
                .iter()
                .filter(|e| e.probability > 0.)
                .all(
                    |e| (e.rewards[crate::fury::rotation::Reward::SuddenDeathConsumed as usize]
                        > 0.)
                        == consume
                ));
            let hit = law.levels[0].reap.unwrap()[0];
            let base = m.phases[0].phases.up.physical;
            assert_eq!(
                r.reap,
                if consume {
                    hit.damage * base * 1.01
                } else {
                    0.
                }
            );
            assert_eq!(cursor.spin.target.stacks, 1);
            if consume {
                assert_eq!(on_consume.target.stacks, 5);
            }
        }
    }

    #[test]
    fn three_demise_stacks_produce_eight_pairs_and_clear_on_the_last_pair() {
        let m = prepared();
        let mut c = m.initial(Rage::default());
        c.spin.demise = Aura {
            left: 180_000_000,
            stacks: 3,
        };
        let mut ticks = 0.;
        let mut spent = 0.;
        for i in 0..3 {
            let (r, _) = m
                .row(&mut c, m.clock(30_000_000).unwrap(), Some(0.5), &mut vec![])
                .unwrap();
            ticks += r.bladestorm_ticks;
            spent += r.demise_stacks_spent;
            assert_eq!(c.spin.demise.stacks, if i == 2 { 0 } else { 3 });
        }
        assert_eq!((ticks, spent), (8., 3.));
    }

    #[test]
    fn fourth_rampage_and_its_strike_observe_debuff_expiry_while_autos_do_not() {
        let m = prepared();
        let law = m.slayer.as_ref().unwrap();
        let impact = 3 * law.rampage_us;
        let price = |left| {
            let mut c = m.initial(Rage::from_points(100.).unwrap());
            if left > 0 {
                c.spin.target = Aura { left, stacks: 5 };
            }
            let (r, _) = m
                .row(&mut c, m.clock(30_000_000).unwrap(), Some(0.5), &mut vec![])
                .unwrap();
            assert_eq!(r.rampages, 1.);
            r
        };
        let plain = price(0);
        let exact = price(impact);
        let active = price(impact + 1);
        assert!(exact.damage > plain.damage && active.damage > exact.damage);
        assert_eq!(plain.slayer, exact.slayer);
        assert_eq!(active.slayer, plain.slayer * 1.05);
        assert_eq!(price(3 * m.unit).damage, price(3 * m.unit + 1).damage);
    }

    #[test]
    fn a_pair_without_overwhelming_blades_cannot_refresh_an_execute_debuff() {
        let m = model(&build(&[112284, 117417]));
        let law = m.slayer.as_ref().unwrap();
        let mut c = m.initial(Rage::default());
        c.spin.target = Aura {
            left: m.unit,
            stacks: 4,
        };
        let split = law.locked(&c, true).unwrap()[0];
        let w = law.window(&c, split, 10 * m.unit).unwrap();
        assert_eq!(w.ticks[0].after, 4);
        assert_eq!(w.periodic(m.unit - 1, 0.), 1.04);
        assert_eq!(w.periodic(m.unit, 0.), 1.);
        assert_eq!(w.uptime, m.unit);
        assert_eq!(w.next.target, Aura::default());
    }

    #[test]
    fn rounded_last_pair_cannot_be_pulled_across_a_terminal_cut() {
        let m = prepared();
        let mut c = m.initial(Rage::default());
        let d = 2 * m.unit;
        c.spin.bolt = 5 * m.unit;
        c.spin = Spin {
            degree: 6,
            end: d + 3000,
            next_tick: d + 3000,
            ..c.spin
        };
        let law = m.slayer.as_ref().unwrap();
        let split = law.locked(&c, false).unwrap()[0];
        let early = law.window(&c, split, d + 2999).unwrap();
        assert_eq!((early.n, early.terminal), (0, d + 2999));
        let at = law.window(&c, split, d + 3000).unwrap();
        assert_eq!((at.n, at.terminal), (1, d + 3000));
        c.spin.end = d - 3000;
        c.spin.next_tick = c.spin.end;
        assert_eq!(law.window(&c, split, d).unwrap().locked, d - 3000);
    }

    #[test]
    fn last_five_seconds_enable_an_unbuffed_cast_without_unlocking_storm_bolt() {
        let m = model(&build(&[112284, 112198, 118850]));
        let mut c = m.initial(Rage::default());
        let clock = m.clock(5_000_000).unwrap();
        assert_ne!(
            m.begin(&mut c, m.clock(5_000_001).unwrap()).unwrap().1[0].action,
            Some(Action::Bladestorm)
        );
        let (r, _) = m.row(&mut c, clock, Some(0.2), &mut vec![]).unwrap();
        assert_eq!(r.bladestorm_casts, 1.);
        assert_eq!(m.begin(&mut c, clock).unwrap().1[0].action, None);
        assert_eq!(r.bladestorm_rage, r.bladestorm_ticks * 5.);
    }
}
