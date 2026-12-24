use super::*;
use retail_combat::haste::Change;

const ID: u32 = 288613;

// Penetrating Shots multiplies the full critical hit before other
// bonuses apply to the excess over a regular hit (action_t::total_crit_bonus).
pub(super) struct Critical {
    chance: f64,
    penetrating: f64,
    base_bonus: f64,
}
impl Critical {
    pub fn new(
        chance: f64,
        pierce: bool,
        damage: crate::critical::CriticalDamage,
    ) -> Result<Self, Error> {
        let penetrating = if pierce {
            spell(459783)
                .ok_or(Error::Unavailable)?
                .effects()
                .find(|e| e.effect.index == 2)
                .ok_or(Error::Unavailable)?
                .raw()
                / 100.
        } else {
            0.
        };
        Ok(Self {
            chance,
            penetrating,
            base_bonus: damage.bonus(),
        })
    }
    pub fn bonus(&self, buff: f64) -> f64 {
        self.base_bonus + (1. + self.base_bonus) * self.penetrating * (self.chance + buff)
    }
}
#[derive(Clone)]
pub(super) struct Trueshot {
    pub duration: Ms,
    pub cooldown: Ms,
    pub rapid: f64,
    pub aimed: f64,
    pub normal_interval: Ms,
    pub fast_interval: Ms,
    pub crit: [[f64; 3]; 4],
    pub item_crit: [(f64, f64); 2],
    pub crit_state: [(f64, f64); 4],
}

impl Trueshot {
    pub fn new(
        haste: f64,
        critical: Critical,
        vision: bool,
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
        let crit = critical.chance;
        let vision_bonus = |index| -> Result<f64, Error> {
            if !vision {
                return Ok(0.);
            }
            let effect = spell(474738)
                .ok_or(Error::Unavailable)?
                .effects()
                .find(|e| {
                    e.effect.index == index
                        && e.effect.op == Op::Flat
                        && e.effect.targets.contains(&ID)
                })
                .ok_or(Error::Unavailable)?;
            Ok(effect.raw() / 100.)
        };
        let chance = bonus(3, Op::CritChance)? + vision_bonus(1)?;
        let damage = bonus(4, Op::Multiplier)? + vision_bonus(2)?;
        // A missile rolls its result at release but action_t::impact computes
        // the bonus using the current Trueshot and Penetrating Shots values.
        let crit_state = std::array::from_fn(|state| {
            let extra = if state & 1 != 0 { chance } else { 0. };
            let bonus = if state & 2 != 0 {
                damage * critical.bonus(chance)
            } else {
                critical.bonus(0.)
            };
            (extra, bonus)
        });
        let factors = crit_state.map(|(delta, bonus)| {
            let factor = |c: f64, b: f64| {
                (1. + (c + delta).min(1.) * bonus * b) / (1. + c.min(1.) * b * critical.bonus(0.))
            };
            [
                factor(crit, crit_bonus),
                factor(crit + extra, crit_bonus),
                factor(crit + auto_crit, 1.),
            ]
        });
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
            // Generic item actions inherit the crit chance and Penetrating
            // Shots but not Trueshot's class-specific bonus damage.
            item_crit: [
                (crit, critical.bonus(0.)),
                (crit + chance, critical.bonus(chance)),
            ],
            crit_state,
            crit: factors,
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
        if let Some(n) = self
            .accessories
            .as_ref()
            .and_then(|a| a.stacks(self.updated))
        {
            shot.amount *= self.plan.accessories.as_ref().unwrap().ap[n];
        }
        shot.buffed = self.venom.as_ref().is_some_and(|v| v.active);
        if self.ts_end.is_some() {
            shot.spell |= finish::LAUNCH;
        }
        if let Some(r) = &self.runes {
            // The enchant never changes the event timeline, so no additional
            // expiration event is needed. The shot owns its release state.
            let insight = self
                .venom
                .as_ref()
                .and_then(|v| v.mastery.as_ref())
                .is_some_and(|(_, p)| self.updated < p.end);
            shot.spell = (shot.spell & finish::LAUNCH)
                | omnium::encode(shot.spell & !finish::LAUNCH, r.clock.stacks(), insight);
        }
        shot.spell |= self.bullseye.header();
        shot
    }
}

#[test]
fn live_recharge_and_crit_caps() {
    // At 1050 haste the first Aimed Shot starts its cooldown before Trueshot.
    let t = Trueshot::new(
        1. / 0.8042405410345458,
        Critical::new(0.2, false, Default::default()).unwrap(),
        false,
        0.75,
        0.,
        1.,
        0.,
    )
    .unwrap();
    assert!((t.crit[1][0] - 1.3 / 1.2).abs() < 1e-12);
    assert!((t.crit[2][0] - 1.24 / 1.2).abs() < 1e-12);
    assert_eq!((t.duration, t.cooldown), (15000, 120000));
    assert_eq!((t.normal_interval, t.fast_interval), (12063, 8616));
    assert_eq!((500. * t.aimed) as Ms, 357);
    assert_eq!((2000. * t.aimed) as Ms, 1428);
    assert_eq!((16000. * t.rapid) as Ms, 10000);
    assert!((t.crit[3][0] - 1.36 / 1.2).abs() < 1e-12);
    assert!((t.crit[3][1] - 2.2 / 1.95).abs() < 1e-12);
    assert_eq!(
        Change::new(t.rapid, 1.).unwrap().cooldown(15000, 20702),
        Ok(24123)
    );
}
