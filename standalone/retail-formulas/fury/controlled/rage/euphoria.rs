//! Violent Euphoria is applied after the last Bladestorm tick.
//! Precompute both clocks once. Only in-flight timers change at transitions.
use super::{execute, spell, CombatStats, Fighter, Ms, Weapon};
use retail_combat::{haste::Change, Error};

pub(super) struct Plan {
    pub duration: Ms,
    gain: Change,
    loss: Change,
    pub swings: [Ms; 2],
    pub gcd: Ms,
    bt: Ms,
    rb: Ms,
    pub execute: execute::Plan,
}
impl Plan {
    pub fn prepare(
        mut stats: CombatStats,
        weapons: [Weapon; 2],
        build: &crate::fury::Fury,
    ) -> Result<Self, crate::Error> {
        let buff = spell(1270731).ok_or(crate::Error::Entry)?;
        let base = 1. + stats.haste;
        let fast = base * (1. + buff.effects[0].value / 100.);
        stats.haste = fast - 1.;
        let change =
            |a: f64, b: f64| Change::new(a.recip(), b.recip()).map_err(|_| crate::Error::Stats);
        let bt = spell(23881).unwrap().timing;
        let rb = spell(85288).unwrap().timing;
        let interval = |ms: Ms| (ms as f64 / fast) as Ms;
        Ok(Self {
            duration: super::super::duration(buff.id),
            gain: change(base, fast)?,
            loss: change(fast, base)?,
            swings: weapons.map(|w| interval(w.speed_ms)),
            gcd: interval(bt.gcd_ms.unwrap()).max(750),
            bt: interval(bt.cooldown_ms.unwrap()),
            rb: interval(rb.charges.unwrap().recharge_ms),
            // Fast Execute supplies only the cooldown and RPPM. Damage
            // continues to use the fully modified hands on RagePlan.
            execute: execute::Plan::prepare(stats, 1., build)?,
        })
    }
}
fn swing_at(delta: Change, now: Ms, due: Ms) -> Result<Ms, Error> {
    // At expiration a swing can already be due on this event. Keep it
    // in the current pass. A shortened future swing needs a new event.
    if due <= now {
        return Ok(due);
    }
    Ok(delta.swing(now, due)?.max(now + 1))
}

#[test]
fn expiration_does_not_postpone_a_due_swing() {
    let slow = Change::new(1. / 1.15, 1.).unwrap();
    let fast = Change::new(1., 1. / 1.15).unwrap();
    assert_eq!(swing_at(slow, 11972, 11972), Ok(11972));
    assert_eq!(swing_at(fast, 3972, 3973), Ok(3973));
}

impl Fighter<'_> {
    pub(super) fn set_euphoria(&mut self, now: Ms, active: bool) -> Result<(), Error> {
        let p = self.plan;
        let fast = p.euphoria.as_ref().unwrap();
        let delta = if active { fast.gain } else { fast.loss };
        self.euphoria_end = if active { now + fast.duration } else { Ms::MAX };
        for swing in &mut self.swings {
            *swing = swing_at(delta, now, *swing)?;
        }
        let r = &mut self.rotation;
        r.bt = delta.cooldown(now, r.bt)?;
        r.bt_interval = if active { fast.bt } else { p.common.bt_cd };
        r.rb.retime(delta, if active { fast.rb } else { p.common.rb_cd })?;
        // SimC uses the actual recharge event directly on reschedule.
        r.rb_guard = false;
        self.execute.ready = delta.cooldown(now, self.execute.ready)?;
        // A queued action is waiting on its own cooldown, not the GCD.
        if let Some(action) = self.queued {
            r.gcd = match action {
                super::Action::Strike(super::StrikeFamily::Bloodthirst, _) => r.bt.max(now),
                super::Action::Strike(super::StrikeFamily::RagingBlow, _) => r.rb_ready().max(now),
                super::Action::Execute => self.execute.ready.max(now),
                _ => r.gcd,
            };
        }
        Ok(())
    }
}
