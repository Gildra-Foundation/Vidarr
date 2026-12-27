//! Rating procs shared by weapon slots. The driver owns one timer even
//! when both weapons have different ranks of the same enchantment.
use crate::Ms;
use crate::{Error, WEAPON_RATINGS};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Stat {
    Mastery,
    Haste,
}
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct RatingProc {
    pub id: u32,
    pub trigger: u32,
    pub buff: u32,
    pub stat: Stat,
    pub rate: f64,
    pub duration: Ms,
    pub rating: f64,
}

#[derive(Default, Debug, PartialEq)]
pub struct Pair {
    pub mastery: Option<RatingProc>,
    pub haste: Option<RatingProc>,
}
impl Pair {
    pub fn prepare(ids: [Option<u32>; 2]) -> Result<Self, Error> {
        let mut rules = Self::default();
        for id in ids.into_iter().flatten() {
            let rule = WEAPON_RATINGS
                .iter()
                .find(|r| r.id == id)
                .ok_or(Error::Entry)?;
            let slot = match rule.stat {
                Stat::Mastery => &mut rules.mastery,
                Stat::Haste => &mut rules.haste,
            };
            if let Some(old) = slot {
                if (old.trigger, old.buff, old.rate, old.duration)
                    != (rule.trigger, rule.buff, rule.rate, rule.duration)
                {
                    return Err(Error::Entry);
                }
                old.rating += rule.rating;
                old.id = old.id.min(id);
            } else {
                *slot = Some(*rule);
            }
        }
        for r in [&mut rules.mastery, &mut rules.haste].into_iter().flatten() {
            r.rating = r.rating.floor();
        }
        Ok(rules)
    }
}

#[test]
fn same_driver_merges_before_rounding() {
    for high in [7983, 8041] {
        let amount = |a, b| {
            let pair = Pair::prepare([a, b]).unwrap();
            pair.mastery.or(pair.haste).unwrap().rating
        };
        assert_eq!(amount(Some(high), None), 125.);
        assert_eq!(amount(Some(high), Some(high)), 251.);
        assert_eq!(amount(Some(high - 1), Some(high)), 226.);
    }
    assert_eq!(
        Pair::prepare([Some(7983), Some(8041)]).unwrap(),
        Pair::prepare([Some(8041), Some(7983)]).unwrap()
    );
    assert!(Pair::prepare([None, Some(7967)]).is_err());
}

#[derive(Clone, Copy, Debug)]
pub struct HuntRule {
    pub trigger: u32,
    pub rate: f64,
    pub duration: Ms,
    pub rating: f64,
    pub mastery_share: f64,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum Hunt {
    Humanoid,
    Beast,
    Raid,
}
pub struct RiteRule {
    pub trigger: u32,
    pub rate: f64,
    pub duration: Ms,
    pub favor: f64,
    pub ranks: [(u32, f64); 2],
}
impl RiteRule {
    pub fn amount(&self, ids: [Option<u32>; 2]) -> Result<Option<f64>, Error> {
        let mut total = 0.;
        let mut count = 0;
        for id in ids.into_iter().flatten() {
            if let Some((_, value)) = self.ranks.iter().find(|r| r.0 == id) {
                // spell_query prints 120.999944 for the integral 121 rating.
                total += value.round();
                count += 1;
            }
        }
        if count == 0 {
            return Ok(None);
        }
        if count != ids.into_iter().flatten().count() {
            return Err(Error::Entry);
        }
        Ok(Some(total))
    }
}

pub struct RitualRule {
    pub trigger: u32,
    pub rate: f64,
    pub duration: Ms,
    pub rating: f64,
}
