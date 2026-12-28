//! Periodic reference for manual Recklessness with background Avatar.
//! Degree is elapsed GCD thirds, not another coordinate of the combat state.
use super::super::{
    windows::{berserker::HITS, credit_us, BerserkerRates, Usage},
    wounds::storm::TickLaw,
    Action,
};
use super::berserk::{clock::Mark, Table};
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
    // The base balance already includes the rank-dependent Rampage cost
    // and cooldown. Replace only damage terms, conditional on the mark
    // and the original source row. No strength multiplier is applied to
    // an average over different swing phases or different stack counts.
    fn stack_rewards(
        &self,
        balance: &mut cycle::Balance<State, Mode, TERMS>,
        table: &Table,
    ) -> Result<(BerserkerRates, [f64; 2]), Failure> {
        let clock = table.clock;
        let unit = self.up.strikes.gcd_us;
        let root = (Mark::default(), 0u64);
        // A non-accelerated boundary can skip up to five degrees. On an
        // accelerated clock the solver uses a lower bound in decisions.
        let result = balance.observe_periodic(
            root,
            clock.memory() + 5,
            |mut s, m, row, d, (mark, left)| -> Result<_, Failure> {
                let slot = HITS
                    .iter()
                    .position(|&(_, count, _)| row[count as usize] > 0.);
                let odyn = row[Reward::OdynCasts as usize] > 0.;
                let action = if odyn {
                    Some(Action::OdynsFury)
                } else {
                    slot.map(|i| HITS[i].0)
                };
                if action.is_none() && row[Reward::IdleFraction as usize] == 0. {
                    return Err(InvalidLaw.into());
                }
                let length = d * unit;
                let frame = table.frame(self, mark, m.first, action)?;
                let w = frame.window;
                let mut out = [0.; 16];
                out[14] = row[Reward::OdynDps as usize];
                out[15] = row[Reward::OdynDot as usize];
                let applied = action == Some(Action::Bloodbath);
                let active = frame.active();
                let mut next = 0;
                if active || applied || left > 0 {
                    if m.first {
                        self.activate(&mut s)?;
                    }
                    let model = self.during(s, m.left).0;
                    let effects = frame.effects(s, action, m.left)?;
                    if applied || left > 0 {
                        let terms = self.wounds.as_ref().ok_or(Error::Entry)?;
                        let (remain, [damage, ticks]) = terms.bath_reward(
                            &TickLaw::new(model, s, action, &effects),
                            m.left,
                            length,
                            applied,
                            left,
                            Some(frame),
                        )?;
                        next = remain;
                        out[12] = damage;
                        out[13] = ticks;
                    }
                    if active {
                        let hit = frame.hit(s, action, model, &effects, length, None)?;
                        if let Some(i) = slot {
                            out[i] = hit.direct;
                        }
                        if odyn {
                            out[14] = hit.direct;
                        }
                        if row[Reward::OdynTicks as usize] > 0. {
                            let cast = model.odyn.ok_or(Error::Entry)?;
                            let source = self.odyn.as_ref().ok_or(Error::Entry)?;
                            out[15] = cast
                                .reward(
                                    model,
                                    s,
                                    action,
                                    &effects,
                                    source,
                                    Some(frame),
                                    m.left,
                                    length,
                                )?
                                .1[0];
                        }
                        out[7] = hit.lightning;
                        out[8] = hit.autos;
                        let [stacks, up] = w.integrals(length);
                        out[9] = stacks as f64 / 3e6;
                        out[10] = up as f64 / 3e6;
                        out[11] = f64::from(w.granted);
                    }
                }
                if !active {
                    if let Some(i) = slot {
                        out[i] = row[HITS[i].2 as usize];
                    }
                    out[7] = row[Reward::LightningDps as usize];
                    out[8] = row[Reward::WeaponDps as usize];
                }
                Ok(((w.next(d), next), out))
            },
        )?;
        let r = &mut balance.rates.per_second;
        for (i, (_, _, reward)) in HITS.iter().enumerate() {
            r[*reward as usize] = result[i];
        }
        r[Reward::LightningDps as usize] = result[7];
        r[Reward::WeaponDps as usize] = result[8];
        r[Reward::OdynDps as usize] = result[14];
        r[Reward::OdynDot as usize] = result[15];
        let stacks = BerserkerRates {
            mean_stacks: result[9],
            uptime: result[10],
            granted_per_second: result[11],
            rampage_reck_per_second: r[Reward::RampageReck as usize],
        };
        if (stacks.mean_stacks - stacks.granted_per_second * clock.duration as f64 / 3e6).abs()
            > 1e-8
            || stacks.uptime > 1. + 1e-9
            || stacks.uptime > stacks.mean_stacks + 1e-9
        {
            return Err(InvalidLaw.into());
        }
        Ok((stacks, [result[12], result[13]]))
    }

    pub(in crate::fury::rotation) fn periodic(
        &self,
        stacks: Option<&Table>,
    ) -> Result<(Rates<TERMS>, Usage), Failure> {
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
        let mut balance = if let Some(anger) = cast.anger {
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
        if let Some(periodic) = &self.wounds {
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
        }
        let (berserker, [bleed, ticks]) = if let Some(table) = stacks {
            self.stack_rewards(&mut balance, table)?
        } else if let Some(periodic) = &self.wounds {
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
            (Default::default(), result)
        } else {
            (Default::default(), [0.; 2])
        };
        let r = &balance.rates.per_second;
        if let Some(source) = self.wounds.as_ref().and_then(|b| b.bloodbath.as_ref()) {
            let expected = r[Reward::BloodbathPerSecond as usize] * source.ticks as f64;
            if (ticks - expected).abs() > 1e-8 {
                return Err(InvalidLaw.into());
            }
        }
        let seconds = balance.seconds;
        let mut usage = Usage {
            anger: balance.clock,
            berserker,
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
