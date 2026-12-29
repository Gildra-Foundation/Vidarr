//! Fury periodic rewards in thirds of a microsecond. Advance across a
//! constant stat interval (0, dt]. The caller can split off the last third
//! when a tick coincides with a change of aura, speed or target debuff.
use super::super::{Action, Error, Failure, Reward, Slayer};
use crate::{
    fury::{
        bloodbath::Bleed,
        rotation::{hybrid::rolling::Rolling, Model},
    },
    spell,
};
use std::{cmp::Ordering, sync::LazyLock};

// A prepared Rend term already contains the rounded precombat period.
// Recovering the raw period from that value would round the interval twice.
fn rend_period(haste: f64) -> Result<u32, Error> {
    static MS: LazyLock<Option<f64>> = LazyLock::new(|| {
        let effect = spell(388539)?.effects.iter().find(|e| e.id == 1024287)?;
        Some(effect.period * 1000.)
    });
    let ms = (MS.ok_or(Error::Entry)? * haste).round();
    if !(1. ..=f64::from(u32::MAX / 3000)).contains(&ms) {
        return Err(Error::Stats);
    }
    Ok(ms as u32 * 3000)
}

fn thirds(us: u64) -> Result<u32, Error> {
    u32::try_from(us.checked_mul(3).ok_or(Error::Overflow)?).map_err(|_| Error::Overflow)
}

// Bloodbath adds a full duration without restarting tick progress. Odyn
// cannot overlap itself, and the first tick can have a cast-specific lag.
#[derive(Clone, Copy, Default, PartialEq, Eq, PartialOrd, Ord, Debug)]
struct Fixed {
    next: u32,
    period: u32,
    count: u32,
}

impl Fixed {
    fn apply(&mut self, b: Bleed, lag_us: u64) -> Result<(), Error> {
        let period = thirds(b.period_us)?;
        if period == 0 || b.duration_us == 0 || b.duration_us % b.period_us != 0 {
            return Err(Error::Entry);
        }
        let count = u32::try_from(b.duration_us / b.period_us).map_err(|_| Error::Overflow)?;
        if self.count == 0 {
            self.next = period.checked_add(thirds(lag_us)?).ok_or(Error::Overflow)?;
            self.period = period;
        } else if self.period != period || lag_us != 0 {
            return Err(Error::Entry);
        }
        self.count = self.count.checked_add(count).ok_or(Error::Overflow)?;
        Ok(())
    }

    fn advance(&mut self, dt: u64) -> u32 {
        if self.count == 0 {
            return 0;
        }
        let Some(after) = dt.checked_sub(u64::from(self.next)) else {
            self.next -= dt as u32;
            return 0;
        };
        let period = u64::from(self.period);
        let full = 1 + after / period;
        if full >= u64::from(self.count) {
            let count = self.count;
            *self = Self::default();
            count
        } else {
            self.count -= full as u32;
            self.next = (period - after % period) as u32;
            full as u32
        }
    }
}

// dot.cpp:815–822,942–969. A refresh extends the end, preserving the
// scheduled tick. Rend reads haste only to schedule the next full tick.
#[derive(Clone, Copy, Default, PartialEq, Eq, PartialOrd, Ord, Debug)]
struct Pandemic {
    left: u32,
    next: u32,
    period: u32,
}

impl Pandemic {
    fn apply(&mut self, duration_us: u64, period: u32) -> Result<(), Error> {
        let duration = thirds(duration_us)?;
        if period == 0 || duration == 0 {
            return Err(Error::Stats);
        }
        if self.left == 0 {
            self.period = period;
            self.next = period;
        }
        let carry = u64::from(self.left).min(3 * u64::from(duration) / 10);
        self.left = duration.checked_add(carry as u32).ok_or(Error::Overflow)?;
        Ok(())
    }

    fn advance(
        &mut self,
        dt: u64,
        period: impl FnOnce() -> Result<u32, Error>,
    ) -> Result<f64, Error> {
        if self.left == 0 {
            return Ok(0.);
        }
        let active = dt.min(u64::from(self.left)) as u32;
        let mut ticks = 0.;
        if active < self.next {
            self.next -= active;
        } else {
            let after = active - self.next;
            self.period = period()?;
            ticks = 1. + f64::from(after / self.period);
            self.next = self.period - after % self.period;
        }
        self.left -= active;
        if self.left == 0 {
            // dot.cpp:1156–1167, action.cpp:5214–5216. A partial tick
            // uses the original interval of the outstanding payment.
            ticks += f64::from(self.period - self.next) / f64::from(self.period);
            *self = Self::default();
        }
        Ok(ticks)
    }
}

// Preserve the exact rolling weight in the sparse frontier key, as in
// hybrid::wounds::Pending, even after multiple overlapping Executes.
#[derive(Clone, Copy, Default, Debug)]
struct Wounds(Rolling);

impl PartialEq for Wounds {
    fn eq(&self, other: &Self) -> bool {
        self.0.key() == other.0.key()
    }
}
impl Eq for Wounds {}
impl PartialOrd for Wounds {
    fn partial_cmp(&self, other: &Self) -> Option<Ordering> {
        Some(self.cmp(other))
    }
}
impl Ord for Wounds {
    fn cmp(&self, other: &Self) -> Ordering {
        self.0.key().cmp(&other.0.key())
    }
}

#[derive(Clone, Copy, Default, PartialEq, Eq, PartialOrd, Ord, Debug)]
pub(super) struct Dots {
    wounds: Wounds,
    bath: Fixed,
    odyn: Fixed,
    gushing: Pandemic,
    rend: Pandemic,
}

impl Dots {
    pub(super) fn next_tick(&self) -> Option<u64> {
        [
            self.wounds.0.key()[2],
            u64::from(self.bath.next),
            u64::from(self.odyn.next),
            u64::from(self.gushing.next.min(self.gushing.left)),
            u64::from(self.rend.next.min(self.rend.left)),
        ]
        .into_iter()
        .filter(|&t| t != 0)
        .min()
    }

    // One application per actual impact, including a contact from
    // Unhinged. Only the original crit refreshes Gushing Wound.
    pub(super) fn apply(
        &mut self,
        law: Option<&Slayer>,
        model: &Model,
        action: Action,
        blood_crit: bool,
        attack_haste: f64,
        r: &mut Reward,
    ) -> Result<(), Failure> {
        match action {
            Action::Bloodthirst | Action::Bloodbath => {
                if action == Action::Bloodbath {
                    self.bath.apply(model.bleed.ok_or(Error::Entry)?, 0)?;
                }
                if let Some(cold) = model.cold.filter(|_| blood_crit) {
                    let b = cold.bleed;
                    self.gushing.apply(b.duration_us, thirds(b.period_us)?)?;
                    r.gushing_applications += 1.;
                }
            }
            Action::Whirlwind | Action::ThunderClap | Action::ThunderBlast => {
                // M70 sc_warrior.cpp:4063,4188. With Crashing Thunder
                // both replacements apply the same Rend on impact, once
                // per parent even when Flashing Skies adds another bolt.
                let bleed = if action == Action::Whirlwind {
                    law.and_then(|law| law.levels[0].rend)
                } else {
                    model.thunder_rend
                };
                if let Some(b) = bleed {
                    self.rend.apply(b.duration_us, rend_period(attack_haste)?)?;
                    r.rend_applications += 1.;
                }
            }
            Action::Execute => {
                if let Some(b) = model.wounds {
                    self.wounds.0.advance(
                        3 * b.period_us,
                        b.duration_us / b.period_us,
                        true,
                        0,
                        |_, _| unreachable!(),
                    )?;
                }
            }
            Action::OdynsFury => {
                let cast = model.odyn.ok_or(Error::Entry)?;
                if self.odyn.count != 0 {
                    return Err(Error::Stats.into());
                }
                self.odyn.apply(cast.spell.bleed, cast.offsets[0])?;
            }
            _ => {}
        }
        Ok(())
    }

    /// Accumulate the separate periodic rewards only. The caller adds
    /// the appropriate components to total damage once, retaining the
    /// option of sharing transitions between builds with and without Rend.
    pub(super) fn advance(
        &mut self,
        law: Option<&Slayer>,
        model: &Model,
        level: u8,
        reck: bool,
        enraged: bool,
        borne: f64,
        overwhelmed: f64,
        attack_haste: f64,
        dt: u64,
        r: &mut Reward,
    ) -> Result<(), Failure> {
        if dt == 0 {
            return Ok(());
        }
        let bath = self.bath.advance(dt);
        let odyn = self.odyn.advance(dt);
        let rend = self.rend.advance(dt, || rend_period(attack_haste))?;
        let period = self.gushing.period;
        let gushing = self.gushing.advance(dt, || Ok(period))?;
        let mut weight = 0.;
        if self.wounds.0.active() {
            let [period, ticks, ..] = self.wounds.0.key();
            self.wounds
                .0
                .advance(period, ticks, false, dt, |_, amount| weight += amount)?;
        }
        let up = usize::from(enraged);
        let scale = borne * overwhelmed;
        if bath != 0 {
            r.bath += f64::from(bath) * model.bleed.ok_or(Error::Entry)?.damage[up] * scale;
        }
        if odyn != 0 {
            #[cfg(feature = "slayer-audit")]
            {
                r.audit.odyn_ticks += f64::from(odyn);
            }
            r.odyn +=
                f64::from(odyn) * model.odyn.ok_or(Error::Entry)?.spell.bleed.damage[up] * scale;
        }
        if weight > 0. {
            r.wounds += weight * model.wounds.ok_or(Error::Entry)?.damage[up] * scale;
        }
        if rend > 0. {
            let bleed = match law {
                Some(slayer) => slayer
                    .levels
                    .get(2 * usize::from(level) + usize::from(reck))
                    .and_then(|terms| terms.rend),
                None => model.thunder_rend,
            };
            r.rend += rend * bleed.ok_or(Error::Entry)?.damage[up] * scale;
        }
        if gushing > 0. {
            // Use tick-time Avatar, Recklessness and strength. ColdSteel.bleed
            // already includes Bloodborne for the entire pandemic duration.
            #[cfg(feature = "slayer-audit")]
            {
                let mode = up | (usize::from(reck) << 1) | (usize::from(model.avatar) << 2);
                let ticks = r
                    .audit
                    .gushing_ticks
                    .get_mut(usize::from(level))
                    .ok_or(Error::Stats)?;
                ticks[mode] += gushing;
            }
            let bleed = model.cold.ok_or(Error::Entry)?.bleed;
            r.gushing += gushing * bleed.damage[up] * overwhelmed;
        }
        Ok(())
    }
}

#[cfg(test)]
mod paths;

#[cfg(test)]
mod tests {
    use super::super::super::tests::{build, candidate, model};
    use super::*;

    const SEC: u64 = 3_000_000;
    fn close(a: f64, b: f64) {
        assert!((a - b).abs() <= 1e-10 * b.abs().max(1.), "{a} vs {b}");
    }

    #[test]
    fn rend_refresh_preserves_outstanding_interval_and_only_the_next_tick_reads_haste() {
        let m = model(&build(&[137472]));
        let p = m.phases[0].phases.snapshot(false, false);
        let law = m.slayer.as_ref().unwrap();
        let base = law.levels[0].rend.unwrap();
        let mut dots = Dots::default();
        let mut r = Reward::default();
        let advance = |dots: &mut Dots, dt, haste, r: &mut Reward| {
            dots.advance(Some(law), p, 0, false, false, 1., 1., haste, dt, r)
                .unwrap()
        };
        dots.apply(Some(law), p, Action::Whirlwind, false, 1., &mut r)
            .unwrap();
        advance(&mut dots, 2 * SEC, 1., &mut r);
        dots.apply(Some(law), p, Action::Whirlwind, false, 0.5, &mut r)
            .unwrap();
        assert_eq!(dots.next_tick(), Some(SEC));
        advance(&mut dots, SEC - 1, 0.5, &mut r);
        assert_eq!(r.rend, 0.);
        advance(&mut dots, 1, 0.5, &mut r);
        close(r.rend, base.damage[0]);
        assert_eq!(dots.next_tick(), Some(3 * SEC / 2));
        // New end at 2 + 15 + 4.5 = 21.5 s. Twelve more full ticks
        // through second 21 and one third of the 1.5 s interval.
        advance(&mut dots, 18 * SEC, 0.5, &mut r);
        assert_eq!(dots.next_tick(), Some(SEC / 2));
        advance(&mut dots, SEC / 2, 1., &mut r);
        close(r.rend, (13. + 1. / 3.) * base.damage[0]);
        assert_eq!(dots, Dots::default());
        assert_eq!(r.rend_applications, 2.);
        assert_eq!(rend_period(0.750_2).unwrap(), 2_251 * 3000);
    }

    #[test]
    fn clap_and_blast_share_rend_and_price_each_tick_under_current_buffs() {
        use crate::fury::{priority::Branch, Fury};

        for extra in [&[137472][..], &[117413], &[117413, 137472]] {
            let ids = [
                112261, 112265, 112277, 117400, 117402, 112205, 117382, 117394, 112281, 112285,
            ]
            .into_iter()
            .chain(extra.iter().copied())
            .map(|id| (id, 1))
            .collect::<Vec<_>>();
            let build = Fury::new(&ids).unwrap();
            let c = candidate(&build);
            let prepare = build
                .model_factory_timed(
                    Branch::Thane,
                    c.race,
                    c.items,
                    c.full_plate,
                    c.weapons,
                    c.target,
                    c.resolution,
                    None,
                    crate::fury::rotation::TableMode::Live,
                )
                .unwrap();
            let plain = prepare(false, false, 0).unwrap();
            let avatar = prepare(false, true, 0).unwrap();
            let reck = prepare(true, false, 0).unwrap();
            let mut dots = Dots::default();
            let mut r = Reward::default();
            dots.apply(None, &plain, Action::ThunderClap, false, 1., &mut r)
                .unwrap();
            dots.advance(None, &plain, 0, false, false, 1., 1., 1., 2 * SEC, &mut r)
                .unwrap();
            dots.apply(None, &avatar, Action::ThunderBlast, false, 0.5, &mut r)
                .unwrap();
            if extra.len() == 1 {
                assert_eq!(dots, Dots::default());
                assert_eq!(r.rend_applications, 0.);
                continue;
            }
            assert_eq!(r.rend_applications, 2.);
            assert_eq!(dots.rend.left, (19 * SEC + SEC / 2) as u32);
            assert_eq!(dots.next_tick(), Some(SEC));
            let tick = |m: &Model| m.thunder_rend.unwrap().damage[0];
            close(tick(&avatar), 1.2 * tick(&plain));
            assert!(tick(&reck) > tick(&plain));
            dots.advance(None, &avatar, 0, false, false, 1.2, 1., 0.5, SEC, &mut r)
                .unwrap();
            close(r.rend, 1.2 * tick(&avatar));
            assert_eq!(dots.next_tick(), Some(3 * SEC / 2));
            dots.advance(None, &reck, 0, true, false, 1., 1., 1., 3 * SEC / 2, &mut r)
                .unwrap();
            close(r.rend, 1.2 * tick(&avatar) + tick(&reck));
            assert_eq!(dots.next_tick(), Some(3 * SEC));
            assert_eq!(r.damage, 0.);
        }
    }

    #[test]
    fn only_a_crit_refreshes_gushing_and_bloodborne_is_included_once() {
        let m = model(&build(&[112270, 112271, 112281, 119139]));
        let p = m.phases[0].phases.snapshot(true, false);
        let law = m.slayer.as_ref().unwrap();
        let mut dots = Dots::default();
        let mut r = Reward::default();
        dots.apply(Some(law), p, Action::Bloodthirst, true, 1., &mut r)
            .unwrap();
        dots.advance(
            Some(law),
            p,
            0,
            true,
            true,
            1.2,
            1.04,
            0.7,
            2 * SEC - 1,
            &mut r,
        )
        .unwrap();
        let before = dots;
        dots.apply(Some(law), p, Action::Bloodthirst, false, 1., &mut r)
            .unwrap();
        assert_eq!(dots, before);
        dots.apply(Some(law), p, Action::Bloodbath, true, 1., &mut r)
            .unwrap();
        assert_eq!(dots.next_tick(), Some(1));
        dots.advance(
            Some(law),
            m.phases[0].phases.snapshot(false, false),
            0,
            false,
            false,
            1.2,
            1.04,
            1.,
            1,
            &mut r,
        )
        .unwrap();
        close(r.gushing, law.levels[0].gushing.unwrap().damage[0] * 1.04);
        assert_eq!(r.gushing_applications, 2.);
        assert_eq!(r.bath, 0.);
        assert_eq!(r.damage, 0.);
        assert_eq!(dots.gushing.left, 23_400_000 - 1);
    }

    #[test]
    fn thane_ticks_use_active_avatar_and_recklessness_without_reapplying_bloodborne() {
        use crate::fury::{priority::Branch, Fury};
        let build = Fury::new(&[
            (112261, 1),
            (112265, 1),
            (112277, 1),
            (117400, 1),
            (117402, 1),
            (112281, 1),
            (112270, 1),
            (112271, 1),
            (119139, 1),
        ])
        .unwrap();
        let c = candidate(&build);
        let prepare = build
            .model_factory(
                Branch::Thane,
                c.race,
                c.items,
                c.full_plate,
                c.weapons,
                c.target,
                c.resolution,
                None,
            )
            .unwrap();
        let cast = prepare(true, false, 0).unwrap();
        let avatar = prepare(false, true, 0).unwrap();
        let plain = prepare(false, false, 0).unwrap();
        let mut r = Reward::default();
        let mut dots = Dots::default();
        dots.apply(None, &cast, Action::Bloodbath, true, 1., &mut r)
            .unwrap();
        let tick = |model: &Model| model.cold.unwrap().bleed.damage[0];
        let bath = |model: &Model| model.bleed.unwrap().damage[0] * 1.2;
        close(tick(&avatar), tick(&plain) * 1.2);
        assert!(tick(&cast) > tick(&plain));
        // Avatar covers the Gushing tick at 2s and Bloodbath at 3s.
        // Ticks at 4s and 6s have neither buff, even on a shared deadline.
        for (m, dt) in [(&cast, 2 * SEC - 1), (&avatar, SEC + 1), (&plain, 3 * SEC)] {
            dots.advance(None, m, 0, m.recklessness, false, 1.2, 1., 1., dt, &mut r)
                .unwrap();
        }
        assert_eq!(dots, Dots::default());
        close(r.gushing, tick(&avatar) + 2. * tick(&plain));
        close(r.bath, bath(&avatar) + bath(&plain));
        assert_eq!(r.gushing_applications, 1.);
        assert_eq!(r.damage, 0.);
    }

    #[test]
    fn rolling_execute_and_additive_bloodbath_keep_distinct_clocks_during_odyn() {
        let m = model(&build(&[112281, 119139, 112301, 136451, 136735]));
        let law = m.slayer.as_ref().unwrap();
        let p = m.phases[0].phases.snapshot(true, false);
        let mut dots = Dots::default();
        let mut r = Reward::default();
        for action in [Action::Bloodbath, Action::Execute, Action::OdynsFury] {
            dots.apply(Some(law), p, action, false, 1., &mut r).unwrap();
        }
        let pay = |dots: &mut Dots, dt, r: &mut Reward| {
            dots.advance(Some(law), p, 0, true, true, 1., 1.05, 0.55, dt, r)
                .unwrap();
        };
        pay(&mut dots, SEC / 2, &mut r);
        for action in [Action::Bloodbath, Action::Execute] {
            dots.apply(Some(law), p, action, false, 1., &mut r).unwrap();
        }
        let wound = 1.05 * p.wounds.unwrap().damage[1];
        let bath = 1.05 * p.bleed.unwrap().damage[1];
        let odyn = 1.05 * p.odyn.unwrap().spell.bleed.damage[1];
        let mut single = dots;
        let mut whole = Reward::default();
        pay(&mut single, 12 * SEC - SEC / 2, &mut whole);
        assert_eq!(dots.next_tick(), Some(SEC / 2));
        pay(&mut dots, SEC / 2, &mut r);
        close(r.wounds, wound * 12. / 7.);
        close(r.odyn, odyn);
        assert_eq!(r.bath, 0.);
        pay(&mut dots, 2 * SEC, &mut r);
        close(r.bath, bath);
        pay(&mut dots, 9 * SEC, &mut r);
        close(r.wounds, 12. * wound);
        close(r.odyn, 4. * odyn);
        close(r.bath, 4. * bath);
        close(r.wounds, whole.wounds);
        close(r.odyn, whole.odyn);
        close(r.bath, whole.bath);
        assert_eq!(dots, single);
        assert_eq!(dots, Dots::default());
    }
}
