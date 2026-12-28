//! Shared manual cooldowns. Collapse the zero-time APL prefix into
//! the law of the following decision. All nonzero holding rewards,
//! including any idle overshoot, belong to the previous decision.
use super::{Branch, Failure, Fury, Model, Rage, Reward, State, TERMS};
use crate::{
    markov::{
        cycle::{self, Band},
        rates::Rates,
    },
    Error,
};

#[derive(Default)]
pub(super) struct Usage {
    pub reck: f64,
    pub avatar: f64,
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
    snap: bool,
    // At most one aura boundary can fall inside any legal holding time.
    expiry: Option<(usize, u64)>,
}

pub(super) fn balance(
    fury: &Fury,
    branch: Branch,
    plain: Model,
    prepare: impl Fn(bool, bool) -> Result<Model, Failure>,
) -> Result<(Rates<TERMS>, Usage), Failure> {
    let mut snap = false;
    let mut timer = 0;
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
        snap |= cast.snap_induction;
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
            models.push(prepare(start < durations[0], start < durations[1])?);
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
                    snap: false,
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
                    snap: false,
                    expiry: Some((after, remains)),
                },
                power: 1,
            });
        }
        start = end;
    }
    if grant != Rage::default() || snap {
        // Only the leading coefficient receives the activation grant. It
        // changes affordability before evaluating the first attack.
        let first = bands[0];
        if first.power > 1 {
            bands[0].power -= 1;
            bands.insert(0, Band { power: 1, ..first });
        }
        bands[0].mode.activation = grant;
        bands[0].mode.snap = snap;
    }
    // A row ending before the first expiry has the full mode's law.
    // The leading activation has its own cap and priority, so it cannot
    // be used as a representative for any of the later coefficients.
    let mut full = None;
    for (i, b) in bands.iter_mut().enumerate() {
        if b.mode.activation != Rage::default() || b.mode.snap {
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
    let law = |mut s: State, m: Mode| -> Result<_, Failure> {
        let model = &models[m.current];
        let expiry = m.expiry.map(|(i, us)| (&models[i], us));
        if m.activation == Rage::default() && !m.snap {
            return model.row_expiring(s, None, expiry);
        }
        // The DBC grant occurs before Recklessness, so no generator
        // multiplier applies. Cap it before any spending or refund.
        let gain = model
            .rage
            .balance(s.rage, Rage::default(), m.activation)?
            .ok_or(Error::Stats)?;
        s.rage = gain.remaining;
        let overflow = m.snap
            && s.blast
                .grant(model.blast.as_ref().ok_or(Error::Entry)?[0].max_stacks);
        let mut outcomes = model.row_expiring(s, None, expiry)?;
        for e in &mut outcomes {
            e.rewards[Reward::BlastGranted as usize] += f64::from(m.snap);
            e.rewards[Reward::BlastWasted as usize] += f64::from(overflow);
            e.rewards[Reward::Generated as usize] += m.activation.points();
            e.rewards[Reward::Wasted as usize] += gain.wasted.points();
            e.rewards[Reward::ActivationRage as usize] = m.activation.points();
            e.rewards[Reward::ActivationWaste as usize] = gain.wasted.points();
        }
        Ok(outcomes)
    };
    let balance = if extra != 0 {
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
                snap: false,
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
    let [bleed, ticks] = if let Some(periodic) = models[0].bleed {
        let reward = balance.observe(0u64, |s, m, r, d, left| {
            let expiry = m
                .expiry
                .map(|(i, us)| (&models[i], us))
                .filter(|(after, _)| after.avatar || r[Reward::AvatarExtensions as usize] == 0.);
            models[m.current].bleed_reward(s, r, left, d * unit, divisor, expiry)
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
    let seconds = balance.seconds;
    if (rates.per_second[Reward::ActivationRage as usize] * seconds - grant.points()).abs() > 1e-8 {
        return Err(crate::markov::Error::InvalidLaw.into());
    }
    let [reck, avatar] = durations;
    let avatar_up = avatar as f64 / 1e6 / seconds
        + extra as f64 / 1e6 * rates.per_second[Reward::AvatarExtensions as usize];
    // Integrating each rounded holding time independently has at most
    // half a microsecond of error per decision.
    if extra > 0 && (avatar_up - rates.per_second[Reward::ExtendedAvatarTime as usize]).abs() > 2e-6
    {
        return Err(crate::markov::Error::InvalidLaw.into());
    }
    let usage = Usage {
        bleed,
        ticks,
        reck: f64::from(reck > 0) / seconds,
        avatar: f64::from(avatar > 0) / seconds,
        reck_up: reck as f64 / 1e6 / seconds,
        avatar_up,
        overlap: reck.min(avatar) as f64 / 1e6 / seconds,
    };
    Ok((rates, usage))
}
