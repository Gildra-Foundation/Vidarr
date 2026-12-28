//! Shared manual cooldowns. Collapse the zero-time APL prefix into
//! the law of the following decision. All nonzero holding rewards,
//! including any idle overshoot, belong to the previous decision.
pub(super) mod berserker;
use super::super::cooldowns::AngerManagement;
use super::{storm, Branch, Failure, Fury, Model, Rage, Reward, State, TERMS};
use crate::{
    markov::{
        cycle::{self, Band},
        rates::Rates,
    },
    Error,
};
pub use berserker::BerserkerRates;

#[derive(Default)]
pub(super) struct Usage {
    pub berserker: BerserkerRates,
    pub anger: cycle::ClockRates,
    pub reck: f64,
    pub avatar: f64,
    pub storm_charges: f64,
    pub reck_up: f64,
    pub avatar_up: f64,
    pub overlap: f64,
    pub ticks: f64,
    pub bleed: f64,
}

#[derive(Clone, Copy, Eq, PartialEq, Hash)]
struct Mode {
    current: usize,
    activation: Rage,
    berserk_stacks: u8,
    snap: bool,
    storm_charges: u8,
    prefix: u64,
    // At most one aura boundary can fall inside any legal holding time.
    expiry: Option<(usize, u64)>,
}

/// Anger Management reads one gross spend at the decision boundary.
/// Refunds and resource grants may still differ between destinations.
pub(super) fn credit_us(
    talent: AngerManagement,
    outcomes: &[crate::markov::Outcome<State, TERMS>],
) -> Result<u64, Failure> {
    let cost = |e: &crate::markov::Outcome<State, TERMS>| e.rewards[Reward::Spent as usize];
    let spent = cost(outcomes.first().ok_or(Error::Entry)?);
    if outcomes.iter().any(|e| cost(e) != spent) {
        return Err(crate::markov::Error::InvalidLaw.into());
    }
    Ok(talent.reduction_us(Rage::from_points(spent)?)?)
}

pub(super) fn balance(
    fury: &Fury,
    branch: Branch,
    plain: Model,
    prepare: impl Fn(bool, bool, u8) -> Result<Model, Failure>,
) -> Result<(Rates<TERMS>, Usage), Failure> {
    let mut snap = false;
    let mut storm_charges = 0;
    let mut berserk_stacks = 0;
    let mut proc_us = 0;
    let mut timer = 0;
    let mut anger = None;
    let mut extra = 0;
    let mut grant = Rage::default();
    let mut durations = [0; 2];
    let mut cuts = Vec::new();
    for (i, entry) in [112281, 112285].into_iter().enumerate() {
        if fury.entry(entry).is_none() {
            continue;
        }
        let cast = if i == 0 {
            fury.recklessness_cooldown()?
        } else {
            fury.avatar_cooldown()?
        };
        if timer > 0 && timer != cast.cooldown_ms * 1000 {
            return Err(Error::Entry.into());
        }
        anger = cast.anger;
        snap |= cast.snap_induction;
        storm_charges += cast.storm_charges;
        berserk_stacks += cast.berserk_stacks;
        proc_us += cast.storm_duration_ms * 1000;
        extra += cast.blast_extension_ms * 1000;
        grant = Rage::from_points(grant.points() + cast.rage.points())?;
        timer = cast.cooldown_ms * 1000;
        durations[i] = cast.duration_ms * 1000;
        cuts.push(durations[i]);
    }
    cuts.push(timer);
    cuts.sort_unstable();
    cuts.dedup();
    let unit = plain.strikes.gcd_us;
    // Slayer always has a filler. Thane may wait at most two GCDs
    // for Bloodthirst. A charge debt can end on a third of a GCD.
    let (divisor, max_delay) = if branch == Branch::Slayer {
        (1, 1)
    } else {
        (3, 6)
    };
    if unit == 0
        || plain
            .ww_delay
            .iter()
            .chain(&plain.rampage_delay)
            .any(|&us| us > unit)
    {
        return Err(Error::Stats.into());
    }
    let mut models = vec![plain];
    let mut bands = Vec::new();
    let mut start = 0u64;
    for (i, &end) in cuts.iter().enumerate() {
        let base = (start * divisor).div_ceil(unit);
        let limit = (end * divisor).div_ceil(unit);
        let current = if end == timer {
            0
        } else {
            models.push(prepare(start < durations[0], start < durations[1], 0)?);
            models.len() - 1
        };
        if limit < base + max_delay {
            return Err(Error::Stats.into());
        }
        // Only the last few coefficients can straddle an expiry. All
        // earlier powers share the same sparse transition and reward rows.
        let mut split = limit;
        if end != timer {
            let avatar_priority = models[current].blast.is_some() && end == durations[1];
            while split > base {
                let j = split - 1;
                let may_cross = ((j + max_delay) * unit + divisor / 2) / divisor > end;
                // Thane APL 89 may change even if no strike crosses the
                // actual boundary. Equality at two seconds is excluded.
                let early_blast =
                    avatar_priority && end - (j * unit + divisor / 2) / divisor < 2_000_000;
                if !may_cross && !early_blast {
                    break;
                }
                split -= 1;
            }
        }
        if split > base {
            bands.push(Band {
                shared_before: None,
                mode: Mode {
                    current,
                    activation: Rage::default(),
                    berserk_stacks: 0,
                    snap: false,
                    storm_charges: 0,
                    prefix: 0,
                    expiry: None,
                },
                power: (split - base) as usize,
            });
        }
        for j in split..limit {
            let remains = end - (j * unit + divisor / 2) / divisor;
            let after = if cuts[i + 1] == timer { 0 } else { current + 1 };
            bands.push(Band {
                shared_before: None,
                mode: Mode {
                    current,
                    activation: Rage::default(),
                    berserk_stacks: 0,
                    snap: false,
                    storm_charges: 0,
                    prefix: 0,
                    expiry: Some((after, remains)),
                },
                power: 1,
            });
        }
        start = end;
    }
    if grant != Rage::default() || snap || storm_charges > 0 || berserk_stacks > 0 {
        // Only the leading coefficient receives the activation grant. It
        // changes affordability before evaluating the first attack.
        let first = bands[0];
        if first.power > 1 {
            bands[0].power -= 1;
            bands.insert(0, Band { power: 1, ..first });
        }
        bands[0].mode.activation = grant;
        bands[0].mode.berserk_stacks = berserk_stacks;
        bands[0].mode.snap = snap;
        bands[0].mode.storm_charges = storm_charges;
    }
    // A row ending before the first expiry has the full mode's law.
    // The leading activation has its own cap and priority, so it cannot
    // be used as a representative for any of the later coefficients.
    let mut full = None;
    for (i, b) in bands.iter_mut().enumerate() {
        if b.mode.activation != Rage::default()
            || b.mode.snap
            || b.mode.storm_charges > 0
            || b.mode.berserk_stacks > 0
        {
            continue;
        }
        if let Some((after, cut)) = b.mode.expiry {
            let model = &models[b.mode.current];
            if model.blast.is_some() && model.avatar && !models[after].avatar && cut < 2_000_000 {
                // A different action can be chosen at the start of this row.
                continue;
            }
            if let Some((source, current)) = full {
                if current == b.mode.current {
                    b.shared_before = Some((source, cut));
                }
            }
        } else {
            full = Some((i, b.mode.current));
        }
    }
    let storm_active = if storm_charges > 0 {
        if divisor != 3
            || proc_us <= unit
            || durations[1] <= durations[0]
            || (extra != 0 && extra < unit)
            || durations[1] - durations[0] <= max_delay * unit / divisor
        {
            return Err(Error::Entry.into());
        }
        Some(
            models
                .iter()
                .position(|m| m.avatar && !m.recklessness)
                .ok_or(Error::Entry)?,
        )
    } else {
        None
    };
    let law = |mut s: State, m: Mode| -> Result<_, Failure> {
        let model = &models[m.current];
        let expiry = m.expiry.map(|(i, us)| (&models[i], us));
        let storm = storm_active.map(|i| storm::Window {
            active: &models[i],
            odyn: None,
            reck: None,
            prefix: m.prefix,
            proc_us,
            extension_us: extra,
        });
        let charges = u8::from(m.snap) + m.storm_charges;
        if m.activation == Rage::default() && charges == 0 {
            return model.row_expiring(s, None, expiry, storm);
        }
        // The DBC grant occurs before Recklessness, so no generator
        // multiplier applies. Cap it before any spending or refund.
        let gain = model
            .rage
            .balance(s.rage, Rage::default(), m.activation)?
            .ok_or(Error::Stats)?;
        s.rage = gain.remaining;
        // APL 85–86. Snap precedes the hard cast. All grants
        // refresh the same timer, including any wasted at the cap.
        let mut overflow = 0u8;
        for _ in 0..charges {
            overflow += u8::from(
                s.blast
                    .grant(model.blast.as_ref().ok_or(Error::Entry)?[0].max_stacks),
            );
        }
        if m.storm_charges > 0 {
            s.clap = Default::default();
        }
        let mut outcomes = model.row_expiring(s, None, expiry, storm)?;
        for e in &mut outcomes {
            e.rewards[Reward::BlastGranted as usize] += f64::from(charges);
            e.rewards[Reward::BlastWasted as usize] += f64::from(overflow);
            e.rewards[Reward::Generated as usize] += m.activation.points();
            e.rewards[Reward::Wasted as usize] += gain.wasted.points();
            e.rewards[Reward::ActivationRage as usize] = m.activation.points();
            e.rewards[Reward::ActivationWaste as usize] = gain.wasted.points();
        }
        Ok(outcomes)
    };
    // APL 87–104: line 102 cannot preempt Execute with Wrath or without
    // Execute. With no replacements, Hack and Slash or Recklessness,
    // Blast follows urgent Rampage regardless of the Avatar deadline.
    // Without Thunder acceleration or rage from bolts, the remaining
    // Avatar time affects rewards and eligibility for a new grant.
    // With Burst of Power the active chance of an additional bolt
    // also changes the odds of each successor, but not its support.
    let block_aura = storm_active.is_some()
        && (models[0].wrath || models[0].execute.is_none())
        && extra == 0
        && durations[0] == 0
        && [112276, 136070, 118834]
            .iter()
            .all(|id| fury.entry(*id).is_none())
        && models.iter().all(|m| {
            m.fold_blast_age == models[0].fold_blast_age
                && !m.replaced
                && !m.recklessness
                && !m.capacitance
                && m.bleed.is_none()
                && m.fold_power_age == models[0].fold_power_age
                && m.lightning.iter().all(|l| l.rage == Rage::default())
                && m.rampage_delay.iter().all(|&d| d < unit)
        });
    let mut balance = if let Some(credit) = anger {
        if divisor != 1 || durations[1] != 0 || durations[0] == 0 {
            return Err(Error::Entry.into());
        }
        cycle::accelerated(&[State::default()], &bands, unit, timer, |s, m| {
            let outcomes = law(s, m)?;
            let reduction = credit_us(credit, &outcomes)?;
            Ok::<_, Failure>((outcomes, reduction))
        })?
    } else if block_aura {
        let coupled = models[0].power.is_some();
        let active = storm_active.ok_or(Error::Entry)?;
        let off = Mode {
            current: 0,
            activation: Rage::default(),
            berserk_stacks: 0,
            snap: false,
            storm_charges: 0,
            prefix: 0,
            expiry: None,
        };
        let count = (timer * divisor).div_ceil(unit) as usize;
        let mut joint = cycle::balance(
            &[State::default()],
            &[
                Band {
                    mode: bands[0].mode,
                    power: 1,
                    shared_before: None,
                },
                Band {
                    mode: if coupled {
                        Mode {
                            current: active,
                            ..off
                        }
                    } else {
                        off
                    },
                    power: count - 1,
                    shared_before: None,
                },
            ],
            unit,
            divisor,
            max_delay as usize,
            |s, m| {
                let mut outcomes = law(s, m)?;
                storm::separate(&mut outcomes)?;
                Ok::<_, Failure>(outcomes)
            },
        )?;
        let partial = |s, left| {
            law(
                s,
                Mode {
                    current: active,
                    expiry: Some((0, (left + divisor / 2) / divisor)),
                    ..off
                },
            )
        };
        let duration = durations[1] * divisor;
        let trigger = proc_us * divisor;
        if coupled {
            // Keep each outcome's two grant indicators until the joint
            // kernel has been assembled by destination. The reserve is
            // represented by the matrix columns, not by the base key.
            (joint.rates, joint.seconds) = joint.coupled_aura(
                unit,
                duration,
                trigger,
                storm::grants,
                |s| {
                    let mut outcomes = law(s, off)?;
                    for e in &mut outcomes {
                        e.next.storm = storm::Reserve::default();
                    }
                    Ok::<_, Failure>(outcomes)
                },
                partial,
            )?;
        } else {
            joint.rates = joint.aura(unit, duration, trigger, storm::grants, partial)?;
        }
        joint
    } else if let Some(active) = storm_active {
        let [reck, avatar] = durations;
        let base: Vec<_> = bands
            .iter()
            .flat_map(|b| std::iter::repeat_n(b.mode, b.power))
            .collect();
        let select = |s: State, j: usize| {
            let time = j as u64 * unit;
            let prefix = (avatar * divisor).saturating_sub(time);
            let held = prefix.min(max_delay * unit);
            if j == 0 || time < reck * divisor {
                return Mode {
                    prefix: held,
                    ..base[j]
                };
            }
            let left = prefix + u64::from(s.storm.0);
            let near = left < 2_000_000 * divisor || left <= max_delay * unit + divisor;
            Mode {
                current: if left > 0 { active } else { 0 },
                activation: Rage::default(),
                berserk_stacks: 0,
                snap: false,
                storm_charges: 0,
                prefix: held,
                expiry: (left > 0 && near).then_some((0, (left + divisor / 2) / divisor)),
            }
        };
        let tail = (avatar * divisor).div_ceil(unit) as usize;
        cycle::conditional_tail(
            &[State::default()],
            tail..base.len(),
            unit,
            divisor,
            max_delay as usize,
            select,
            law,
        )?
    } else if extra != 0 {
        // Count only extensions during this Avatar. The phase index is
        // common to the entire probability vector. For an extension
        // count k its deadline is duration + k * extra. All positions
        // outside a boundary region reuse the same transition law.
        let [reck, avatar] = durations;
        if extra < unit || avatar <= reck || avatar - reck <= max_delay * unit / divisor {
            return Err(Error::Entry.into());
        }
        let active = models
            .iter()
            .position(|m| m.avatar && !m.recklessness)
            .ok_or(Error::Entry)?;
        let base: Vec<_> = bands
            .iter()
            .flat_map(|b| std::iter::repeat_n(b.mode, b.power))
            .collect();
        let select = |s: State, j: usize| {
            let time = (j as u64 * unit + divisor / 2) / divisor;
            if j == 0 || time < reck {
                return base[j];
            }
            let left = (avatar + u64::from(s.extensions) * extra).saturating_sub(time);
            Mode {
                current: if left > 0 { active } else { 0 },
                activation: Rage::default(),
                berserk_stacks: 0,
                snap: false,
                storm_charges: 0,
                prefix: 0,
                expiry: (left > 0
                    && (left < 2_000_000 || left * divisor <= max_delay * unit + divisor))
                    .then_some((0, left)),
            }
        };
        let guarded = |s, m| {
            let outcomes = law(s, m)?;
            // Never drop a live residual buff at a renewal cut. Unsupported
            // haste is rejected on actual reachability, not on mean uptime.
            if outcomes
                .first()
                .is_some_and(|e| avatar + u64::from(e.next.extensions) * extra > timer)
            {
                return Err(Failure::UnsupportedHaste);
            }
            Ok(outcomes)
        };
        cycle::conditional(
            &[State::default()],
            base.len(),
            unit,
            divisor,
            max_delay as usize,
            select,
            guarded,
        )?
    } else {
        cycle::balance(
            &[State::default()],
            &bands,
            unit,
            divisor,
            max_delay as usize,
            law,
        )?
    };
    // Every accelerated renewal must outlast the rolling bleed,
    // including the build without any Berserk stacks.
    if let Some(b) = models[0].bleed {
        balance.require_expired(unit, |r| {
            if r[Reward::BloodbathPerSecond as usize] > 0. {
                b.duration_us
            } else {
                0
            }
        })?;
    }
    let mut berserker = BerserkerRates::default();
    let [bleed, ticks] = if fury.berserker_rank()? > 0 {
        let (stacks, bleed) = berserker::measure(&mut balance, &models, prepare, berserk_stacks)?;
        berserker = stacks;
        bleed
    } else if let Some(periodic) = models[0].bleed {
        let reward = balance.observe(0u64, |s, m, r, d, left| {
            let expiry = m
                .expiry
                .map(|(i, us)| (&models[i], us))
                .filter(|(after, _)| after.avatar || r[Reward::AvatarExtensions as usize] == 0.);
            let started = r[Reward::StormStarted as usize];
            let (next, mut reward) =
                models[m.current].bleed_reward(s, r, left, d * unit, divisor, expiry)?;
            if started > 0. && reward[1] > 0. {
                // A Lightning parent never changes Enrage or applies
                // Bloodbath. Only damage, not the tick count or mark,
                // changes when the new aura covers this whole interval.
                let on = &models[storm_active.ok_or(Error::Entry)?];
                let (_, active) = on.bleed_reward(s, r, left, d * unit, divisor, None)?;
                reward[0] += started * (active[0] - reward[0]);
            }
            Ok::<_, Failure>((next, reward))
        })?;
        let expected = balance.rates.per_second[Reward::BloodbathPerSecond as usize]
            * (periodic.duration_us / periodic.period_us) as f64;
        if (reward[1] - expected).abs() > 1e-10 {
            return Err(crate::markov::Error::InvalidLaw.into());
        }
        reward
    } else {
        [0., 0.]
    };
    let rates = balance.rates;
    let active_rampage = rates.per_second[Reward::RampageReck as usize];
    if fury.berserker_rank()? > 0
        && (berserker.rampage_reck_per_second - active_rampage).abs() > 1e-9
    {
        return Err(crate::markov::Error::InvalidLaw.into());
    }
    berserker.rampage_reck_per_second = active_rampage;
    let seconds = balance.seconds;
    if (rates.per_second[Reward::ActivationRage as usize] * seconds - grant.points()).abs() > 1e-8 {
        return Err(crate::markov::Error::InvalidLaw.into());
    }
    let [reck, avatar] = durations;
    let avatar_up = avatar as f64 / 1e6 / seconds
        + proc_us as f64 / 1e6 * rates.per_second[Reward::StormProcs as usize]
        + extra as f64 / 1e6 * rates.per_second[Reward::AvatarExtensions as usize];
    // Integrating each rounded holding time independently has at most
    // half a microsecond of error per decision.
    if (extra > 0 || proc_us > 0)
        && (avatar_up - rates.per_second[Reward::ExtendedAvatarTime as usize]).abs() > 2e-6
    {
        return Err(crate::markov::Error::InvalidLaw.into());
    }
    let usage = Usage {
        anger: balance.clock,
        berserker,
        bleed,
        ticks,
        reck: f64::from(reck > 0) / seconds,
        avatar: f64::from(avatar > 0) / seconds,
        storm_charges: f64::from(storm_charges) / seconds,
        reck_up: reck as f64 / 1e6 / seconds,
        avatar_up,
        overlap: reck.min(avatar) as f64 / 1e6 / seconds,
    };
    Ok((rates, usage))
}
