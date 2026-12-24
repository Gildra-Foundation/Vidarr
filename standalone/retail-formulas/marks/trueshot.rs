use super::*;
use retail_combat::haste::Change;

const ID: u32 = 288613;

pub(super) struct Trueshot {
    pub duration: Ms,
    pub cooldown: Ms,
    pub rapid: f64,
    pub aimed: f64,
    pub normal_interval: Ms,
    pub fast_interval: Ms,
    pub crit: [f64; 3],
}

impl Trueshot {
    pub fn new(
        haste: f64,
        crit: f64,
        extra: f64,
        auto_crit: f64,
        crit_bonus: f64,
        adjustment_ms: f64,
    ) -> Result<Self, Error> {
        let data = spell(ID).ok_or(Error::Unavailable)?;
        let Some(Lifetime::Finite(duration)) = data.timing.duration else {
            return Err(Error::Unavailable);
        };
        // These two category-specific recharge effects have no generic op.
        let rate = |id| {
            data.effects()
                .find(|e| e.effect.id == id)
                .map(|e| 1. / (1. + e.raw() / 100.))
                .filter(|x| *x > 0. && *x <= 1.)
                .ok_or(Error::Unavailable)
        };
        let bonus = |idx, op| match data
            .effects()
            .find(|e| e.effect.index == idx)
            .ok_or(Error::Unavailable)?
            .evaluate(Stats::default())
        {
            Ok(Value::Number(actual, x)) if actual == op => Ok(x),
            _ => Err(Error::Unavailable),
        };
        let chance = bonus(3, Op::CritChance)?;
        let damage = bonus(4, Op::Multiplier)?;
        let factor =
            |c: f64, b: f64| (1. + (c + chance).min(1.) * damage * b) / (1. + c.min(1.) * b);
        let aimed = rate(752442)?;
        let base = spell(AIMED)
            .and_then(|s| s.timing.charges)
            .ok_or(Error::Unavailable)?
            .recharge_ms as f64
            / haste;
        let cooldown = data.timing.cooldown_ms.ok_or(Error::Unavailable)? as f64 + adjustment_ms;
        if cooldown.fract() != 0. || cooldown <= duration as f64 || adjustment_ms > 0. {
            return Err(Error::Duration);
        }
        Ok(Self {
            duration,
            cooldown: cooldown as Ms,
            rapid: rate(752441)?,
            aimed,
            normal_interval: base as Ms,
            fast_interval: (base * aimed) as Ms,
            crit: [
                factor(crit, crit_bonus),
                factor(crit + extra, crit_bonus),
                factor(crit + auto_crit, 1.),
            ],
        })
    }
}

impl Marks<'_> {
    pub(super) fn set_trueshot(
        &mut self,
        now: Ms,
        t: &Trueshot,
        active: bool,
    ) -> Result<(), Error> {
        let change = |m| {
            if active {
                Change::new(1., m)
            } else {
                Change::new(m, 1.)
            }
        };
        self.pool.as_mut().ok_or(Error::Unavailable)?.retime(
            change(t.aimed)?,
            if active {
                t.fast_interval
            } else {
                t.normal_interval
            },
        )?;
        // SimC adjust_remaining_duration writes ready from the recharge
        // event itself, dropping the 1 ms guard set by cooldown_t::start.
        self.charge_guard = 0;
        self.rapid_ready = change(t.rapid)?.cooldown(now, self.rapid_ready)?;
        if active {
            self.ts_end = Some(now.checked_add(t.duration).ok_or(Error::Duration)?);
            self.ts_ready = now.checked_add(t.cooldown).ok_or(Error::Duration)?;
            self.aimed_rate = t.aimed;
            self.rapid_rate = t.rapid;
        } else {
            self.ts_end = None;
            self.aimed_rate = 1.;
            self.rapid_rate = 1.;
        }
        Ok(())
    }

    pub(super) fn snapshot(&self, mut shot: Shot) -> Shot {
        if let Some(t) = self
            .plan
            .trueshot
            .as_ref()
            .filter(|_| self.ts_end.is_some())
        {
            if self.plan.batch {
                shot.spell |= batch::BOOSTED;
            } else {
                shot.amount *= t.crit[if shot.spell == 75 {
                    2
                } else {
                    usize::from(shot.rolls_mark)
                }];
            }
        }
        shot
    }
}

#[test]
fn live_recharge_and_crit_caps() {
    // At 1050 haste the first Aimed Shot starts its cooldown before Trueshot.
    let t = Trueshot::new(1. / 0.8042405410345458, 0.2, 0.75, 0., 1., 0.).unwrap();
    assert_eq!((t.duration, t.cooldown), (15000, 120000));
    assert_eq!((t.normal_interval, t.fast_interval), (12063, 8616));
    assert_eq!((500. * t.aimed) as Ms, 357);
    assert_eq!((2000. * t.aimed) as Ms, 1428);
    assert_eq!((16000. * t.rapid) as Ms, 10000);
    assert!((t.crit[0] - 1.36 / 1.2).abs() < 1e-12);
    assert!((t.crit[1] - 2.2 / 1.95).abs() < 1e-12);
    assert_eq!(
        Change::new(t.rapid, 1.).unwrap().cooldown(15000, 20702),
        Ok(24123)
    );
}
