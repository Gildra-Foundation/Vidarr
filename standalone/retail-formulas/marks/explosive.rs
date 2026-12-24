//! Single-target Explosive Shot. The secondary cleave has no valid targets.
use super::*;
use retail_combat::periodic::{Refresh, RefreshedTicks};

pub(super) const ID: u32 = 212431;
pub(super) struct Explosive {
    pub tick: Shot,
    pub ticks: RefreshedTicks,
    interval: Ms,
    length: Ms,
    cost: f64,
    cooldown: Ms,
    free_duration: Ms,
}

impl Explosive {
    pub fn extend(&mut self, extra: Ms, damage: f64) -> Result<(), Error> {
        self.length = self.length.checked_add(extra).ok_or(Error::Duration)?;
        self.ticks = RefreshedTicks::new(Refresh::Rolling, self.interval, self.length)?;
        self.tick.amount *= damage;
        Ok(())
    }
    pub fn new(
        build: Sentinel,
        stats: Stats,
        haste: f64,
        yards: f64,
        multiplier: f64,
    ) -> Result<Self, Error> {
        let data = spell(ID).ok_or(Error::Unavailable)?;
        let Cost::Fixed {
            amount: cost,
            resource: "Focus",
            ..
        } = data.cost
        else {
            return Err(Error::Unavailable);
        };
        let duration = |id| match spell(id).ok_or(Error::Unavailable)?.timing.duration {
            Some(Lifetime::Finite(t)) => Ok(t),
            _ => Err(Error::Unavailable),
        };
        let damage = data
            .effects()
            .find(|e| e.effect.index == 1)
            .ok_or(Error::Unavailable)?;
        let Value::Number(Op::DamageTick, base) =
            damage.evaluate(stats).map_err(|_| Error::Unavailable)?
        else {
            return Err(Error::Unavailable);
        };
        let mut length = duration(ID)?;
        if build.detonation {
            let extension = spell(471369)
                .ok_or(Error::Unavailable)?
                .effects()
                .find(|e| {
                    e.effect.targets.contains(&ID) && e.effect.index == 1 && e.effect.op == Op::Flat
                })
                .ok_or(Error::Unavailable)?;
            length = length
                .checked_add(extension.raw() as Ms)
                .ok_or(Error::Duration)?;
        }
        let interval = (damage.effect.period * 1000.).round() as Ms;
        Ok(Self {
            tick: Shot {
                spell: ID,
                rolls_mark: false,
                buffed: false,
                amount: base * multiplier,
                travel: (yards * 1000. / data.yards_per_second.ok_or(Error::Unavailable)?) as Ms,
                gcd: ((data.timing.gcd_ms.ok_or(Error::Unavailable)? as f64 / haste) as Ms)
                    .max(750),
            },
            interval,
            length,
            ticks: RefreshedTicks::new(Refresh::Rolling, interval, length)?,
            cost,
            cooldown: data.timing.cooldown_ms.ok_or(Error::Unavailable)?,
            free_duration: if build.unstable {
                duration(1301778)?
            } else {
                0
            },
        })
    }
}

impl Marks<'_> {
    pub(super) fn try_explosive(&mut self, now: Ms, shot: &Explosive) -> Result<(), Error> {
        let free = now < self.free_until;
        if !free {
            if self.explosive_ready.saturating_sub(now) > 250 || self.focus < shot.cost {
                return Ok(());
            }
            if self.explosive_ready > now {
                self.ready = self.explosive_ready;
                return Ok(());
            }
            self.focus -= shot.cost;
        }
        let after = |ms| now.checked_add(ms).ok_or(Error::Duration);
        self.spends += 1;
        self.last_balance = self.focus;
        self.free_until = if free { 0 } else { after(shot.free_duration)? };
        // A free shot bypasses the existing cooldown, then starts a new one.
        self.explosive_ready = after(shot.cooldown)?;
        self.ready = after(shot.tick.gcd)?;
        self.pending.schedule(after(shot.tick.travel)?, shot.tick)
    }
}
