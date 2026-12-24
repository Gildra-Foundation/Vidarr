//! Single stationary target. A Volley lasts less than its own cooldown,
//! so Salvo's internal cooldown is always ready on the first pulse only.
use super::*;

pub(super) const DAMAGE: u32 = 260247;

pub(super) struct Volley {
    pub tick: Shot,
    cooldown: Ms,
    interval: Ms,
    count: u32,
    salvo: bool,
}

impl Volley {
    pub fn new(haste: f64, amount: f64, salvo: bool) -> Result<Self, Error> {
        let data = spell(260243).ok_or(Error::Unavailable)?;
        let Some(Lifetime::Finite(length)) = data.timing.duration else {
            return Err(Error::Unavailable);
        };
        let interval = (data
            .effects
            .iter()
            .find(|e| e.index == 2)
            .ok_or(Error::Unavailable)?
            .period
            * 1000.)
            .round() as Ms;
        let cooldown = data.timing.cooldown_ms.ok_or(Error::Unavailable)?;
        if interval == 0 || length == 0 || length % interval != 0 || length >= cooldown.div_ceil(2)
        {
            return Err(Error::Unavailable);
        }
        if salvo
            && !spell(400456)
                .ok_or(Error::Unavailable)?
                .effects
                .iter()
                .any(|e| e.index == 1 && e.value >= 1.)
        {
            return Err(Error::Unavailable);
        }
        Ok(Self {
            tick: Shot {
                spell: DAMAGE,
                rolls_mark: false,
                buffed: false,
                amount,
                travel: 0,
                gcd: ((data.timing.gcd_ms.ok_or(Error::Unavailable)? as f64 / haste) as Ms)
                    .max(750),
            },
            cooldown,
            interval,
            count: u32::try_from(length / interval).map_err(|_| Error::Duration)?,
            salvo,
        })
    }
}

impl Marks<'_> {
    pub(super) fn try_volley(&mut self, now: Ms, v: &Volley) -> Result<(), Error> {
        if self.volley_ready.saturating_sub(now) > 250 {
            return Ok(());
        }
        if self.volley_ready > now {
            self.queued = Some(Queued::Volley);
            self.ready = self.volley_ready;
            return Ok(());
        }
        let after = |ms| now.checked_add(ms).ok_or(Error::Duration);
        self.queued = None;
        let first = after(v.interval)?;
        self.ground = Some(PulseTrain::new(first, v.interval, v.count)?);
        if v.salvo {
            // Fixed target and flight time. The background shot shares the
            // rolling dot but consumes neither Focus nor Unstable Trigger.
            let shot = self.plan.explosive.as_ref().ok_or(Error::Unavailable)?.tick;
            self.pending
                .schedule(first.checked_add(shot.travel).ok_or(Error::Duration)?, shot)?;
        }
        self.volley_ready = after(v.cooldown)?;
        self.ready = after(v.tick.gcd)?;
        Ok(())
    }
}
