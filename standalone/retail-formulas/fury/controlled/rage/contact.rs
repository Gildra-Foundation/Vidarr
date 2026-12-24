//! A movement event starts an approach. Contact depends on the actor's
//! speed and available Charge uses, so its return time belongs to each trial.
use super::{opening::Charge, Error, Ms, RagePlan};
use retail_combat::charges::Pool;

#[derive(Clone, Copy)]
pub(super) struct Movement {
    walk: f64,
    enrage: f64,
    rush: f64,
}
impl Movement {
    pub fn prepare(build: &super::super::Fury) -> Self {
        // player_t::base.movement_speed and warrior_t::charge_t.
        let base = 7.;
        let walk = base * (1. + (build.raw(112206, 1) + build.raw(112240, 4)) / 100.);
        Self {
            walk,
            enrage: base * super::super::super::raw(184362, 2) / 100.,
            rush: walk + 5. * base,
        }
    }
}

impl RagePlan {
    /// Each moving, out-of-melee phase begins at this distance. Its duration
    /// must accommodate walking the entire gap even without Charge.
    pub fn with_approach(mut self, yards: f64) -> Result<Self, crate::Error> {
        if !(yards > 5. && yards <= 25.) || (self.mid2.is_none() && self.hunt.is_none()) {
            return Err(crate::Error::Entry);
        }
        let charge = self.charge.as_mut().ok_or(crate::Error::Entry)?;
        charge.approach = Some(yards);
        Ok(self)
    }
}

pub(super) struct Contact {
    uses: Pool,
    speed: Movement,
    distance: f64,
    tick: Ms,
    boost_end: Ms,
    pub casts: u32,
}

impl Contact {
    pub fn new(rule: &Charge) -> Self {
        Self {
            uses: rule.uses.clone(),
            speed: rule.speed,
            distance: 0.,
            tick: Ms::MAX,
            boost_end: 0,
            casts: 0,
        }
    }
    pub fn begin(&mut self, now: Ms, end: Ms, yards: f64) -> Result<(), Error> {
        if now == 0 || end - now <= ((yards - 5.) * 10. / self.speed.walk).ceil() as Ms * 100 {
            return Err(Error::Unsupported);
        }
        self.distance = yards;
        self.tick = now + 100;
        self.boost_end = 0;
        Ok(())
    }
    pub fn advance(&mut self, now: Ms, enraged: f64) -> bool {
        if self.tick == now {
            // SimC movement_ticker_t advances every 100 ms. Both profiles
            // walk at 7.63 yd/s, plus 0.70 while enraged. Charge replaces
            // the non-stacking bonus with 500% of base run speed.
            self.distance -= 0.1
                * if now < self.boost_end {
                    self.speed.rush
                } else {
                    self.speed.walk + self.speed.enrage * enraged
                };
            self.tick = if self.distance > 5. {
                now + 100
            } else {
                Ms::MAX
            };
        }
        self.distance <= 5.
    }
    pub fn next(&self) -> Ms {
        self.tick
    }
    pub fn charge(&mut self, now: Ms) -> Result<bool, Error> {
        self.uses.advance(now)?;
        if self.uses.available() == 0 || now < self.boost_end {
            return Ok(false);
        }
        self.uses.spend()?;
        self.casts += 1;
        if now > 0 {
            self.boost_end = now + (1000. * self.distance / self.speed.rush) as Ms;
        }
        Ok(true)
    }
}

impl super::Fighter<'_> {
    pub fn charge_casts(&self) -> Option<u32> {
        self.contact.as_ref().map(|c| c.casts)
    }
}

#[test]
fn double_time_and_contact_match_the_24_yard_trace() {
    use super::{CombatStats, SlayerTalents};
    let tree =
        SlayerTalents::with_mid2_runes(include_str!("../../../../fury-poc/inputs/MID2.simc"))
            .unwrap();
    let charge = Charge::prepare(CombatStats::probe(), 1., &tree.build).unwrap();
    let mut c = Contact::new(&charge);
    assert!(c.charge(0).unwrap());
    assert_eq!(c.uses.available(), 1);
    assert_eq!(c.uses.next_recharge(), Some(17000));
    assert_eq!(c.begin(0, 4000, 24.), Err(Error::Unsupported));
    assert_eq!(c.begin(10000, 11000, 24.), Err(Error::Unsupported));
    c.begin(10000, 14000, 24.).unwrap();
    for line in include_str!("../../../tests/contact_trace.txt").lines() {
        let now = (line.split_once(' ').unwrap().0.parse::<f64>().unwrap() * 1000.).round() as Ms;
        if let Some((_, tail)) = line.split_once("to_go=") {
            assert_eq!(c.next(), now);
            let remaining = tail
                .split_whitespace()
                .next()
                .unwrap()
                .parse::<f64>()
                .unwrap();
            assert_eq!(c.advance(now, 1.), remaining <= 5.);
            assert!((c.distance - remaining).abs() < 1e-6);
        } else if line.contains("performs Action 'charge'") {
            assert!(c.charge(now).unwrap());
            assert_eq!(c.uses.available(), 0);
        } else if line.contains("is canceled") || line.contains("bloodbath_dot") {
            assert!(!c.advance(now, 1.));
        } else {
            assert!(c.advance(now, 1.));
        }
    }
    assert_eq!(c.casts, 2);
    assert_eq!(c.next(), Ms::MAX);
    assert!(!c.charge(16999).unwrap());
    c.begin(17000, 21000, 24.).unwrap();
    assert!(c.charge(17000).unwrap());
    assert_eq!(c.uses.next_recharge(), Some(34000));
}
