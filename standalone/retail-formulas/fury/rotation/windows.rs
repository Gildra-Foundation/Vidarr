//! Shared manual cooldowns. Collapse the zero-time APL prefix into
//! the law of the following decision. All nonzero holding rewards,
//! including any idle overshoot, belong to the previous decision.
use super::{Branch, Failure, Fury, Model, Rage, State, TERMS};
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
}

#[derive(Clone, Copy)]
struct Mode {
    current: usize,
    // At most one aura boundary can fall inside any legal holding time.
    expiry: Option<(usize, u64)>,
}

pub(super) fn balance(
    fury: &Fury,
    branch: Branch,
    plain: Model,
    prepare: impl Fn(bool, bool) -> Result<Model, Failure>,
) -> Result<(Rates<TERMS>, Usage), Failure> {
    let mut timer = 0;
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
        if (timer > 0 && timer != cast.cooldown_ms * 1000) || cast.rage != Rage::default() {
            return Err(Error::Entry.into());
        }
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
            while split > base && ((split - 1 + max_delay) * unit + divisor / 2) / divisor > end {
                split -= 1;
            }
        }
        if split > base {
            bands.push(Band {
                mode: Mode {
                    current,
                    expiry: None,
                },
                power: (split - base) as usize,
            });
        }
        for j in split..limit {
            let remains = end - (j * unit + divisor / 2) / divisor;
            let after = if cuts[i + 1] == timer { 0 } else { current + 1 };
            bands.push(Band {
                mode: Mode {
                    current,
                    expiry: Some((after, remains)),
                },
                power: 1,
            });
        }
        start = end;
    }
    let (rates, seconds) = cycle::stationary(
        State::default(),
        &bands,
        unit,
        divisor,
        max_delay as usize,
        |s, m| {
            let expiry = m.expiry.map(|(i, us)| (&models[i], us));
            models[m.current].row_expiring(s, None, expiry)
        },
    )?;
    let [reck, avatar] = durations;
    let usage = Usage {
        reck: f64::from(reck > 0) / seconds,
        avatar: f64::from(avatar > 0) / seconds,
        reck_up: reck as f64 / 1e6 / seconds,
        avatar_up: avatar as f64 / 1e6 / seconds,
        overlap: reck.min(avatar) as f64 / 1e6 / seconds,
    };
    Ok((rates, usage))
}
