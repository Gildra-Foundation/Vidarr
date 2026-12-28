//! Periodic reference for manual Recklessness with background Avatar.
//! Degree is elapsed GCD thirds, not another coordinate of the combat state.
use super::super::{
    windows::{credit_us, Usage},
    wounds::storm::TickLaw,
    Action,
};
use super::{Failure, Phases, Reward, State, TERMS};
use crate::{
    markov::{cycle, rates::Rates, Error::InvalidLaw},
    Error,
};

#[derive(Clone, Copy, PartialEq, Eq)]
struct Mode {
    first: bool,
    left: u64,
}

impl Phases {
    pub(in crate::fury::rotation) fn periodic(&self) -> Result<(Rates<TERMS>, Usage), Failure> {
        let cast = self.cast().ok_or(Error::Entry)?;
        if self.down.wounds.is_some() {
            // A rolling weight can survive a renewal. The hybrid carries the
            // actual clock across this cut. Never reset it in the matrix.
            return Err(Failure::UnsupportedTalent(136451));
        }
        let unit = self.up.strikes.gcd_us;
        let end = (3000 * cast.duration_ms).div_ceil(unit);
        let period = self.period().ok_or(Error::Entry)?;
        let law = |mut s: State, m: Mode| -> Result<_, Failure> {
            let [grant, waste] = if m.first {
                self.activate(&mut s)?
            } else {
                [0.; 2]
            };
            let (model, expiry, window) = self.during(s, m.left);
            let mut rows = model.row_expiring(s, None, expiry, Some(window))?;
            if grant > 0. {
                for e in &mut rows {
                    e.rewards[Reward::Generated as usize] += grant;
                    e.rewards[Reward::Wasted as usize] += waste;
                    e.rewards[Reward::ActivationRage as usize] = grant;
                    e.rewards[Reward::ActivationWaste as usize] = waste;
                }
            }
            Ok(rows)
        };
        // Any single decision, including idle waits, lasts at most two
        // GCDs. Keep equality distinct for a tick at the right boundary.
        let select = |d: usize| Mode {
            first: d == 0,
            left: self.remaining(d as u64).min(6 * unit + 1),
        };
        let balance = if let Some(anger) = cast.anger {
            // Compress identical aura modes. Elapsed degree determines the
            // aura and tick deadlines, while credit only changes the return
            // edge to the next activation. A pause can skip several degrees.
            let mut bands: Vec<cycle::Band<Mode>> = Vec::new();
            for d in 0..period as usize {
                let mode = select(d);
                if let Some(last) = bands.last_mut().filter(|b| b.mode == mode) {
                    last.power += 1;
                } else {
                    bands.push(cycle::Band {
                        mode,
                        power: 1,
                        shared_before: None,
                    });
                }
            }
            cycle::accelerated_delayed(
                &[State::default()],
                &bands,
                unit,
                3,
                6,
                1000 * cast.cooldown_ms,
                |s, m| {
                    let rows = law(s, m)?;
                    let saved = credit_us(anger, &rows)?;
                    Ok::<_, Failure>((rows, saved))
                },
            )?
        } else {
            cycle::conditional_tail(
                &[State::default()],
                end as usize..period as usize,
                unit,
                3,
                6,
                |_, d| select(d),
                law,
            )?
        };
        let r = &balance.rates.per_second;
        let [bleed, ticks] = if let Some(periodic) = &self.wounds {
            let source = periodic.bloodbath.as_ref().ok_or(Error::Entry)?;
            // Even vanishingly rare paths must have released all pending
            // ticks before a renewal with an accelerated deadline. A nonzero
            // carry requires the hybrid clock, which retains it at the cut.
            let duration = source
                .period
                .checked_mul(source.ticks)
                .ok_or(Error::Overflow)?;
            balance.require_expired(unit, |row| {
                if row[Reward::BloodbathPerSecond as usize] > 0. {
                    duration
                } else {
                    0
                }
            })?;
            let result = balance.observe(0u64, |mut s, m, row, d, left| -> Result<_, Failure> {
                let applied = row[Reward::BloodbathPerSecond as usize] > 0.;
                if !applied && left == 0 {
                    return Ok((0, [0.; 2]));
                }
                if m.first {
                    self.activate(&mut s)?;
                }
                let (model, expiry, window) = self.during(s, m.left);
                let action = model.choose_in_window(s, expiry)?;
                if applied != (action == Some(Action::Bloodbath)) {
                    return Err(InvalidLaw.into());
                }
                let effects = match window.reck {
                    Some(reck) => model.effects_during_recklessness(s, action, reck)?,
                    None => model.effects(s, action, expiry)?,
                };
                periodic.bath_reward(
                    &TickLaw::new(model, s, action, &effects),
                    m.left,
                    d * unit,
                    applied,
                    left,
                    None,
                )
            })?;
            let expected = r[Reward::BloodbathPerSecond as usize] * source.ticks as f64;
            if (result[1] - expected).abs() > 1e-8 {
                return Err(InvalidLaw.into());
            }
            result
        } else {
            [0.; 2]
        };
        let seconds = balance.seconds;
        let mut usage = Usage {
            anger: balance.clock,
            reck: 1. / seconds,
            reck_up: cast.duration_ms as f64 / 1000. / seconds,
            avatar_up: self.proc_us as f64 / 1e6 * r[Reward::StormProcs as usize],
            overlap: r[Reward::ReckAvatarOverlap as usize],
            bleed,
            ticks,
            ..Default::default()
        };
        usage.berserker.rampage_reck_per_second = r[Reward::RampageReck as usize];
        if (r[Reward::ActivationRage as usize] * seconds - cast.rage.points()).abs() > 1e-8
            || (usage.avatar_up - r[Reward::ExtendedAvatarTime as usize]).abs() > 2e-6
            || usage.overlap > usage.avatar_up.min(usage.reck_up) + 2e-6
        {
            return Err(InvalidLaw.into());
        }
        Ok((balance.rates, usage))
    }
}
