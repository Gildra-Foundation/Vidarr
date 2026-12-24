//! Sentinel single-target Moonlight Chakram, Live 18428cd.
use super::*;

pub(super) const KEY: u32 = 4;
pub(super) const DAMAGE: u32 = 1266081;
const GAP: Ms = 640;

pub(super) struct Chakram {
    pub tick: Shot,
    pub window: Ms,
    hits: u32,
    growth: f64,
    refund: bool,
}

impl Chakram {
    pub fn new(
        hero: hero::Hero,
        extension: Ms,
        amount: f64,
        haste: f64,
        yards: f64,
    ) -> Result<Self, Error> {
        let get = |id| spell(id).ok_or(Error::Unavailable);
        let cast = get(1264949)?;
        let bounces = cast
            .effects()
            .find(|e| e.effect.index == 2)
            .ok_or(Error::Unavailable)?
            .raw();
        if bounces.fract() != 0. || !(0.0..=u32::MAX as f64 - 1.).contains(&bounces) {
            return Err(Error::Unavailable);
        }
        let Some(Lifetime::Finite(window)) = get(1264946)?.timing.duration else {
            return Err(Error::Unavailable);
        };
        let window = window.checked_add(extension).ok_or(Error::Duration)?;
        let growth = if hero.radiant {
            1. + get(1264903)?
                .effects()
                .find(|e| e.effect.index == 1 && e.effect.op == Op::Fraction)
                .ok_or(Error::Unavailable)?
                .raw()
                / 100.
        } else {
            1.
        };
        Ok(Self {
            tick: Shot {
                spell: KEY,
                amount,
                rolls_mark: false,
                buffed: false,
                travel: (yards * 1000. / cast.yards_per_second.ok_or(Error::Unavailable)?) as Ms,
                gcd: ((cast.timing.gcd_ms.ok_or(Error::Unavailable)? as f64 / haste) as Ms)
                    .max(750),
            },
            window,
            hits: 1 + bounces as u32,
            growth,
            refund: hero.stalk,
        })
    }
}

impl Marks<'_> {
    pub(super) fn cast_chakram(&mut self, now: Ms) -> Result<(), Error> {
        let c = self.plan.chakram.as_ref().ok_or(Error::Unavailable)?;
        if self
            .bounces
            .as_ref()
            .and_then(PulseTrain::next_tick)
            .is_some()
        {
            return Err(Error::Unsupported);
        }
        self.chakram_until = 0;
        self.bounce_factor = 1.;
        self.bounces = Some(PulseTrain::new(
            now.checked_add(c.tick.travel).ok_or(Error::Duration)?,
            GAP,
            c.hits,
        )?);
        if c.refund {
            let duration = self
                .plan
                .aimed
                .as_ref()
                .and_then(|a| a.lock)
                .ok_or(Error::Unavailable)?
                .1;
            self.grant_lock(now, duration)?;
        }
        self.ready = now.checked_add(c.tick.gcd).ok_or(Error::Duration)?;
        Ok(())
    }

    pub(super) fn chakram_hit(&mut self, now: Ms) -> Result<Option<Shot>, Error> {
        let Some(train) = &mut self.bounces else {
            return Ok(None);
        };
        if !train.consume(now)? {
            return Ok(None);
        }
        let c = self.plan.chakram.as_ref().ok_or(Error::Unavailable)?;
        // Radiant Edge also applies on the initial impact.
        self.bounce_factor *= c.growth;
        let mut shot = self.snapshot(c.tick);
        shot.amount *= self.bounce_factor;
        Ok(Some(shot))
    }
}
