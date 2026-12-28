//! Avatar of the Storm: a deterministic reserve of aura time in the
//! joint law, including a possible carry across the manual renewal cut.
pub(super) mod berserk;
pub(super) mod odyn;
mod periodic;
use super::super::cooldowns::Cooldown;
use super::{wounds, Effect, Failure, Model, Outcome, Rage, Reward, State, WeaponWindow, TERMS};
use crate::{Error, Ms};
use std::sync::Arc;

/// sc_warrior.cpp:2386–2389,4026–4045. Both Lightning executions test
/// the original aura before either scheduled background cast applies.
/// Capacitance tests the same aura. Only *then* does the new window begin.
pub(super) fn avatar_weights(bolts: u8, q: f64) -> [f64; 3] {
    let no = 1. - q;
    match bolts {
        0 => [1., 0., 0.],
        1 => [no, q, 0.],
        2 => [no * no, 2. * no * q, q * q],
        _ => unreachable!("one ordinary check and at most one Flashing Skies bolt"),
    }
}

pub(super) fn split(effect: Effect, q: f64) -> impl Iterator<Item = (Effect, u8)> {
    avatar_weights(effect.bolts, q)
        .into_iter()
        .enumerate()
        .filter_map(move |(n, w)| {
            (w > 0.).then_some((
                Effect {
                    probability: effect.probability * w,
                    ..effect
                },
                n as u8,
            ))
        })
}

// Time is measured in thirds of a microsecond, like the exponents of
// the Thane product. The common 20s prefix is implicit, not replicated
// in every state. Its end releases the reserve, even inside a holding
// interval. The next hard cast adds its prefix to any surviving balance.
#[derive(Clone, Copy, Default, PartialEq, Eq, PartialOrd, Ord, Hash, Debug)]
pub(super) struct Reserve(pub u32);

/// The two independent deadlines share a single decision and swing phase.
/// Remaining time is measured in thirds of a microsecond.
#[derive(Clone, Copy)]
pub(super) struct Reck<'a> {
    pub left: u64,
    pub down: &'a Model,
    pub up: &'a Model,
    pub both: &'a Model,
    pub plain: &'a Model,
}

#[derive(Clone, Copy)]
pub(super) struct Window<'a> {
    pub active: &'a Model,
    pub odyn: Option<&'a wounds::storm::Source>,
    pub reck: Option<Reck<'a>>,
    pub prefix: u64,
    pub proc_us: u64,
    pub extension_us: u64,
}

struct Timed {
    down: Arc<Model>,
    up: Arc<Model>,
    cast: Cooldown,
}

/// Two reward tables per Recklessness mode with a shared Avatar reserve. Both the
/// stationary solver and selective sampling use this same expiry split.
pub(super) struct Phases {
    timed: Option<Box<Timed>>,
    down: Arc<Model>,
    pub up: Arc<Model>,
    pub wounds: Option<wounds::storm::Terms>,
    pub odyn: Option<wounds::storm::Source>,
    proc_us: u64,
    extension_us: u64,
}

impl Phases {
    pub fn new(down: Model, up: Model, trigger: Ms, extension: Ms) -> Result<Self, Failure> {
        Self::build(down, up, trigger, extension, None)
    }

    pub fn timed(
        down: Model,
        up: Model,
        reck_down: Model,
        reck_up: Model,
        trigger: Ms,
        cast: Cooldown,
    ) -> Result<Self, Failure> {
        if (cast.snap_induction && !down.variable)
            || cast.duration_ms == 0
            || cast.duration_ms >= cast.cooldown_ms
            || !WeaponWindow::independent_buffs(
                &down.autos,
                &up.autos,
                &reck_down.autos,
                &reck_up.autos,
            )
        {
            return Err(Error::Entry.into());
        }
        Self::build(
            down,
            up,
            trigger,
            0,
            Some(Box::new(Timed {
                down: Arc::new(reck_down),
                up: Arc::new(reck_up),
                cast,
            })),
        )
    }

    /// Constant terms on one interval between aura deadlines.
    #[inline]
    pub(in crate::fury::rotation) fn snapshot(&self, reck: bool, avatar: bool) -> &Model {
        self.shared_snapshot(reck, avatar)
    }

    pub(in crate::fury::rotation) fn shared_snapshot(
        &self,
        reck: bool,
        avatar: bool,
    ) -> &Arc<Model> {
        if let Some(t) = self.timed.as_ref().filter(|_| reck) {
            if avatar {
                &t.up
            } else {
                &t.down
            }
        } else if avatar {
            &self.up
        } else {
            &self.down
        }
    }

    /// Alias the unused Avatar column for Slayer and for Thane builds
    /// without either source of the aura.
    pub fn without_avatar(down: Model, timed: Option<(Model, Cooldown)>) -> Result<Self, Failure> {
        let unit = down.strikes.gcd_us;
        let up = timed.as_ref().map_or(&down, |(m, _)| m);
        if unit == 0
            || down.recklessness
            || up.recklessness != timed.is_some()
            || timed.as_ref().is_some_and(|(_, c)| {
                (c.snap_induction && !down.variable)
                    || c.duration_ms == 0
                    || c.duration_ms >= c.cooldown_ms
            })
            || !WeaponWindow::independent_buffs(&down.autos, &down.autos, &up.autos, &up.autos)
            || [&down, up].iter().any(|m| {
                m.avatar
                    || m.strikes.gcd_us != unit
                    || (!m.variable && (m.clap.is_some() || m.blast.is_some()))
                    || m.replaced != (m.bleed.is_some() && m.recklessness)
            })
        {
            return Err(Error::Entry.into());
        }
        let tables = [&down, &down, up, up];
        let wounds = wounds::storm::Terms::collect(tables)?;
        let odyn = wounds::storm::Source::new(tables.map(|m| m.odyn.map(|c| c.spell.bleed)))?;
        let down = Arc::new(down);
        let timed = timed.map(|(model, cast)| {
            let down = Arc::new(model);
            Box::new(Timed {
                up: down.clone(),
                down,
                cast,
            })
        });
        Ok(Self {
            timed,
            wounds,
            odyn,
            up: down.clone(),
            down,
            proc_us: 0,
            extension_us: 0,
        })
    }

    fn build(
        down: Model,
        up: Model,
        trigger: Ms,
        extension: Ms,
        timed: Option<Box<Timed>>,
    ) -> Result<Self, Failure> {
        let unit = up.strikes.gcd_us;
        let proc_us = 1000 * trigger;
        let extension_us = 1000 * extension;
        if unit == 0
            || unit != down.strikes.gcd_us
            || !up.avatar
            || down.avatar
            || (proc_us < 2 * unit && !(down.variable && proc_us == 0))
            || (extension_us > 0 && extension_us <= unit)
            || [&down, &up]
                .into_iter()
                .chain(timed.iter().flat_map(|t| [&*t.down, &*t.up]))
                .any(|m| {
                    m.strikes.gcd_us != unit
                        || m.variable != up.variable
                        || (!m.variable
                            && (m
                                .ww_delay
                                .iter()
                                .chain(&m.rampage_delay)
                                .any(|&us| us > unit)
                                || m.cold.is_some()))
                        || (timed.is_none() && m.bleed.is_some())
                })
        {
            return Err(Error::Entry.into());
        }
        let wounds = match &timed {
            None => wounds::storm::Terms::new(&down, &up)?,
            Some(t) => wounds::storm::Terms::timed(&down, &up, &t.down, &t.up)?,
        };
        let tables = match &timed {
            None => [&down, &up, &down, &up],
            Some(t) => [&down, &up, &t.down, &t.up],
        };
        let odyn = wounds::storm::Source::new(tables.map(|m| m.odyn.map(|c| c.spell.bleed)))?;
        Ok(Self {
            timed,
            odyn,
            wounds,
            down: Arc::new(down),
            up: Arc::new(up),
            proc_us,
            extension_us,
        })
    }

    pub fn bolts(&self) -> impl Iterator<Item = super::LightningStrike> + '_ {
        self.down
            .lightning
            .into_iter()
            .chain(self.up.lightning)
            .chain(
                self.timed
                    .iter()
                    .flat_map(|t| t.down.lightning.into_iter().chain(t.up.lightning)),
            )
    }

    pub fn at(&self, s: State) -> (&Model, Option<(&Model, u64)>, Window<'_>) {
        self.during(s, 0)
    }

    pub fn cast(&self) -> Option<Cooldown> {
        self.timed.as_ref().map(|t| t.cast)
    }

    pub fn period(&self) -> Option<u64> {
        self.cast()
            .map(|c| (3000 * c.cooldown_ms).div_ceil(self.up.strikes.gcd_us))
    }

    pub fn remaining(&self, degree: u64) -> u64 {
        self.cast().map_or(0, |c| {
            (3000 * c.duration_ms).saturating_sub(degree * self.up.strikes.gcd_us)
        })
    }

    /// The uncapped grant precedes both spending and the new generator bonus.
    /// No time elapses and neither the weapon phase nor a strike timer resets.
    pub fn activate(&self, s: &mut State) -> Result<[f64; 2], Failure> {
        let Some(cast) = self.cast() else {
            return Ok([0.; 2]);
        };
        let gain = self
            .down
            .rage
            .balance(s.rage, Rage::default(), cast.rage)?
            .ok_or(Error::Stats)?;
        s.rage = gain.remaining;
        Ok([cast.rage.points(), gain.wasted.points()])
    }

    pub fn during(&self, s: State, reck_left: u64) -> (&Model, Option<(&Model, u64)>, Window<'_>) {
        let left = u64::from(s.storm.0);
        let reck = self.timed.as_ref().filter(|_| reck_left > 0).map(|t| Reck {
            left: reck_left,
            up: &self.up,
            plain: &self.down,
            both: &t.up,
            down: &t.down,
        });
        let (down, up) = reck.map_or((&*self.down, &*self.up), |r| (r.down, r.both));
        let model = if left > 0 { up } else { down };
        let expiry = (left > 0).then_some((down, (left + 1) / 3));
        (
            model,
            expiry,
            Window {
                active: up,
                odyn: self.odyn.as_ref(),
                reck,
                prefix: 0,
                proc_us: self.proc_us,
                extension_us: self.extension_us,
            },
        )
    }

    pub fn stationary(
        &self,
    ) -> Result<
        (
            crate::markov::rates::Rates<TERMS>,
            crate::markov::rolling::Rates,
        ),
        Failure,
    > {
        if self.timed.is_some() {
            return Err(Error::Entry.into());
        }
        if let Some(terms) = &self.wounds {
            return terms.stationary(self);
        }
        let law = crate::markov::rates::balance_hashed(State::default(), |s| {
            let (model, expiry, window) = self.at(s);
            model.row_expiring(s, None, expiry, Some(window))
        })?;
        Ok((law.rates, Default::default()))
    }
}

impl Reserve {
    fn after(self, prefix: u64, elapsed: u64, grant_us: u64) -> Result<Self, Error> {
        let left =
            (u64::from(self.0) + 3 * grant_us).saturating_sub(elapsed.saturating_sub(prefix));
        Ok(Reserve(left.try_into().map_err(|_| Error::Overflow)?))
    }
}

impl Window<'_> {
    pub fn remaining(
        &self,
        before: Reserve,
        delta: Ms,
        procs: u8,
        extends: bool,
    ) -> Result<Reserve, Error> {
        let t = &self.active.strikes;
        if 3 * delta % t.gcd_ms != 0 || (procs > 0 && extends) {
            return Err(Error::Stats);
        }
        let elapsed = (3 * delta / t.gcd_ms) * t.gcd_us;
        let add = self.proc_us * u64::from(procs) + self.extension_us * u64::from(extends);
        before.after(self.prefix, elapsed, add)
    }
}

/// Remove the redundant reserve key only after checking that the
/// conditional distribution of grants is the same at every destination.
/// The caller keeps all immediate rewards, including auto-attack damage
/// from the remainder of an interval that started with a successful bolt.
pub(super) fn separate(row: &mut [Outcome<State, TERMS>]) -> Result<(), Failure> {
    let mut groups: Vec<(State, [f64; 3])> = Vec::new();
    let mut total = [0.; 3];
    for e in row {
        let value = e.rewards[Reward::StormProcs as usize];
        let n = value as usize;
        if n >= total.len()
            || n as f64 != value
            || e.rewards[Reward::StormStarted as usize] != f64::from(n > 0)
        {
            return Err(crate::markov::Error::InvalidLaw.into());
        }
        e.next.storm = Reserve::default();
        total[n] += e.probability;
        match groups.iter_mut().find(|(state, _)| *state == e.next) {
            Some((_, v)) => v[n] += e.probability,
            None => {
                let mut v = [0.; 3];
                v[n] = e.probability;
                groups.push((e.next, v));
            }
        }
    }
    for (_, v) in groups {
        let p = v.iter().sum::<f64>();
        for (x, y) in v.into_iter().zip(total) {
            if (x - p * y).abs() > 1e-12 * p {
                return Err(crate::markov::Error::InvalidLaw.into());
            }
        }
    }
    Ok(())
}

pub(super) fn grants(rewards: &[f64; TERMS]) -> [f64; 2] {
    let starts = rewards[Reward::StormStarted as usize];
    let double = rewards[Reward::StormProcs as usize] - starts;
    [starts - double, double]
}

#[cfg(test)]
mod tests {
    use super::*;
    fn background() -> Phases {
        use super::super::{Branch, Fury, Grid, Weapon};
        let build = Fury::new(&[
            (112261, 1),
            (112265, 1),
            (112277, 1),
            (117400, 1),
            (117402, 1),
            (117404, 1),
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
                crate::armor::Armor::RAID_90.into(),
                Grid::Five.into(),
                None,
            )
            .unwrap();
        Phases::new(
            prepare(false, false, 0).unwrap(),
            prepare(false, true, 0).unwrap(),
            4000,
            0,
        )
        .unwrap()
    }

    #[test]
    fn submicrosecond_avatar_reserve_covers_the_immediate_rampage_hit() {
        let phases = background();
        let cut = 3 * phases.up.rampage_delay[1] as u32;
        for left in [1, cut, cut + 1] {
            let state = State {
                rage: Rage::from_points(100.).unwrap(),
                storm: Reserve(left),
                ..State::default()
            };
            let (m, expiry, window) = phases.at(state);
            let rows = m.row_expiring(state, None, expiry, Some(window)).unwrap();
            let expected = m
                .rampage_delay
                .iter()
                .enumerate()
                .map(|(i, &t)| {
                    let table = if 3 * t < u64::from(left) {
                        &phases.up
                    } else {
                        &phases.down
                    };
                    table.rampage.damage[i]
                })
                .sum::<f64>()
                * m.physical;
            assert!(expected > 0.);
            for row in rows {
                assert_eq!(row.rewards[Reward::RampageDps as usize], expected);
            }
        }
    }

    #[test]
    fn one_raging_blow_can_grant_power_and_avatar_from_the_same_bolt() {
        let phases = background();
        for left in [0, 12_000_000] {
            let state = State {
                bt: phases.down.strikes.gcd_ms,
                storm: Reserve(left),
                ..State::default()
            };
            let (m, expiry, window) = phases.at(state);
            let mut p = [0.; 4];
            for e in m.row_expiring(state, None, expiry, Some(window)).unwrap() {
                assert_eq!(e.rewards[Reward::RagingBlowPerSecond as usize], 1.);
                let avatar = e.rewards[Reward::StormProcs as usize] > 0.;
                let power = e.next.power.count == 2;
                p[usize::from(avatar) * 2 + usize::from(power)] += e.probability;
            }
            let expected = if left == 0 {
                [
                    0.75 + 0.25 * 0.9 * 0.85,
                    0.25 * 0.9 * 0.15,
                    0.25 * 0.1 * 0.85,
                    0.25 * 0.1 * 0.15,
                ]
            } else {
                [1. - 0.325 * 0.15, 0.325 * 0.15, 0., 0.]
            };
            for (a, b) in p.into_iter().zip(expected) {
                assert!((a - b).abs() < 1e-12, "{p:?}");
            }
        }
    }

    fn outcome(bt: Ms, n: u8, probability: f64) -> Outcome<State, TERMS> {
        let mut rewards = [0.; TERMS];
        rewards[Reward::StormProcs as usize] = f64::from(n);
        rewards[Reward::StormStarted as usize] = f64::from(n > 0);
        Outcome {
            next: State {
                bt,
                storm: Reserve(12_000_000 * u32::from(n)),
                ..Default::default()
            },
            probability,
            seconds: 1.,
            rewards,
        }
    }

    #[test]
    fn separate_only_when_each_successor_has_the_same_grant_law() {
        let mut independent = [
            outcome(0, 0, 0.6),
            outcome(0, 1, 0.15),
            outcome(1, 0, 0.2),
            outcome(1, 1, 0.05),
        ];
        separate(&mut independent).unwrap();
        assert!(independent
            .iter()
            .all(|e| e.next.storm == Reserve::default()));
        // Same marginal successor and grant laws, different coupling.
        let mut joint = [
            outcome(0, 0, 0.75),
            outcome(1, 0, 0.05),
            outcome(1, 1, 0.20),
        ];
        assert!(separate(&mut joint).is_err());
        assert!(separate(&mut [outcome(0, 3, 1.)]).is_err());
        let mut wrong = outcome(0, 1, 1.);
        wrong.rewards[Reward::StormStarted as usize] = 0.;
        assert!(separate(&mut [wrong]).is_err());
    }

    #[test]
    fn hard_cast_adds_its_full_duration_to_a_live_short_window() {
        let gcd = 1_234_567;
        let carry = Reserve::default().after(0, 3 * gcd, 4_000_000).unwrap();
        assert_eq!(carry, Reserve(3 * (4_000_000 - gcd) as u32));
        // A Blast during the manual prefix adds to the old balance.
        let longer = carry.after(3 * gcd, 3 * gcd, 2_000_000).unwrap();
        assert_eq!(longer.0, carry.0 + 6_000_000);
        // Keep the fractional remainder even if expiry cuts a decision.
        let left = longer.after(1_000_001, 3 * gcd, 0).unwrap();
        assert_eq!(u64::from(left.0), u64::from(longer.0) - 3 * gcd + 1_000_001);
        assert_eq!(
            left.after(0, u64::from(left.0), 0).unwrap(),
            Reserve::default()
        );
    }

    #[test]
    fn both_checks_precede_both_background_casts() {
        let effect = Effect {
            probability: 0.25,
            bolts: 2,
            ..Default::default()
        };
        let mut p = [0.; 3];
        for (e, k) in split(effect, 0.10) {
            assert_eq!(e.bolts, 2);
            p[k as usize] += e.probability;
        }
        for (actual, expected) in p.into_iter().zip([0.2025, 0.045, 0.0025]) {
            assert!((actual - expected).abs() < 1e-14);
        }
        assert_eq!(split(effect, 0.).count(), 1);
    }
}
