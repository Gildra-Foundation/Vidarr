//! Raging Blow and Crushing Blow share one Opportunist buff. A reset
//! during a buffed attack cannot refresh it (sc_warrior.cpp:4992,5160).
use super::{spell, Ms};

pub(super) struct Plan {
    pub direct: f64,
    pub critical: f64,
    lifetime: Ms,
}
impl Plan {
    pub fn prepare() -> Result<Self, crate::Error> {
        let buff = spell(456120).ok_or(crate::Error::Entry)?;
        let mut factors = None;
        for id in [96103, 85384, 335098, 335100] {
            let target = spell(id).ok_or(crate::Error::Entry)?;
            let direct = buff
                .effects()
                .find_map(|e| e.amount_factor(target, false))
                .ok_or(crate::Error::Entry)?;
            let critical = buff
                .effects()
                .find_map(|e| e.critical_bonus_factor(id))
                .ok_or(crate::Error::Entry)?;
            if factors
                .replace((direct, critical))
                .is_some_and(|pair| pair != (direct, critical))
            {
                return Err(crate::Error::Entry);
            }
        }
        let (direct, critical) = factors.unwrap();
        Ok(Self {
            direct,
            critical,
            lifetime: super::super::duration(buff.id),
        })
    }
}
#[derive(Default)]
pub(super) struct State {
    until: Ms,
    pub uptime: Ms,
}
impl State {
    pub fn up(&self, now: Ms) -> bool {
        now < self.until
    }
    pub fn consume(&mut self, plan: &Plan, now: Ms, reset: bool) {
        self.until = if reset && !self.up(now) {
            now + plan.lifetime
        } else {
            0
        };
    }
    pub fn finish(&mut self, now: Ms, end: Ms) {
        self.uptime += end.min(self.until).saturating_sub(now);
    }
}
#[test]
fn reset_while_active_consumes_the_buff() {
    let plan = Plan::prepare().unwrap();
    assert_eq!((plan.direct, plan.critical), (1.1, 1.1));
    let mut s = State::default();
    s.consume(&plan, 30949, true);
    assert!(s.up(33934));
    s.finish(30949, 33934);
    s.consume(&plan, 33934, true);
    assert!(!s.up(33934));
    s.consume(&plan, 40000, true);
    assert!(s.up(47999));
    assert!(!s.up(48000));
    s.finish(40000, 50000);
    assert_eq!(s.uptime, 10985);
}
