//! Equipped-rate approximation for one archived single-target build.
//! No combat time steps, seed, trials, event queue or fitted market scores.
use super::{equipped::plate_factor, Fury};
use crate::enchants::{Hunt, Pair};
use crate::trinkets::{hunt, keeper};
use crate::{
    raid::{Raid, Skyfury},
    ratings::{Attributes, Ratings, MAGHAR_ORC},
    tier, Error, Op, Stats, Value,
};

const LEDGER: &str = include_str!("slayer_120.txt");

struct Term {
    id: u32,
    rate: f64,
    probability: f64,
    hit: f64,
    crit: f64,
}

#[derive(Clone, Copy)]
struct Snapshot {
    ap: [f64; 2],
    white: [f64; 2],
    speed: [f64; 2],
    crit: f64,
    haste: f64,
    mastery: f64,
    vers: f64,
    two: bool,
    four: bool,
    weapon: bool,
    blade: bool,
}

impl Term {
    fn expected(&self, a: Snapshot, b: Snapshot) -> f64 {
        let id = self.id;
        let item = matches!(id, 1306624 | 1306635 | 1306639);
        let mut p = self.probability + b.crit - a.crit;
        let mut frequency = self.rate;
        if id != 100 {
            frequency *= b.haste / a.haste;
        }
        let power = match id {
            0 | 1 => {
                let i = id as usize;
                frequency *= a.speed[i] / b.speed[i];
                b.white[i] / a.white[i]
            }
            1306624 => {
                if !b.blade {
                    0.
                } else if b.weapon {
                    1.
                } else {
                    1. / crate::ZULJAN.bonus
                }
            }
            1306635 | 1306639 => {
                let z = &crate::ZULJAN;
                if !b.weapon {
                    0.
                } else if b.blade {
                    1.
                } else {
                    z.venom_rate / (z.venom_rate + z.guillotine_rate)
                }
            }
            85384 | 335100 | 163558 | 95738 | 385061 | 184707 | 201364 | 44949 | 199851 => {
                b.ap[1] / a.ap[1]
            }
            _ => b.ap[0] / a.ap[0],
        };
        // Jade: lose the rank-specific damage bonus and approximate the
        // missing crit stacks by one stack over the observed Reck window.
        let mut bonus = 1.;
        if !b.four {
            p -= 0.03 * 0.66196;
            if matches!(id, 23881 | 335096) {
                bonus /= 1.10;
            }
        }
        if !b.two && matches!(id, 96103 | 85384 | 335098 | 335100) {
            bonus /= 1.15;
        }
        if !item {
            bonus *= b.mastery / a.mastery;
        }
        let expected_hit = self.hit + p.clamp(0., 1.) * (self.crit - self.hit);
        frequency * expected_hit * power * bonus * b.vers / a.vers
    }
}

pub struct Slayer {
    reference: Snapshot,
    terms: Vec<Term>,
    params: Parameters,
}
struct Parameters {
    build: Fury,
    raid: crate::raid::Bonuses,
    strength: f64,
    keeper_haste: f64,
    enchant_haste: f64,
    hunt_share: f64,
}

fn mean_keeper() -> f64 {
    // Poisson overlap of independently expiring stacks, with BLP mean
    // renewal rate in the dense-attempt limit. Integrate the empty opening.
    let mean = 6. / 60. * 1.13073;
    let at = |seconds: f64| {
        let lambda = seconds * mean;
        let mut mass = (-lambda).exp();
        let mut sum = 0.;
        let mut left = 1.;
        for n in 0..keeper::CAP {
            sum += mass * keeper::rating(n);
            left -= mass;
            mass *= lambda / (n + 1) as f64;
        }
        sum + left * keeper::rating(keeper::CAP)
    };
    (0..12).map(|i| at(i as f64 + 0.5)).sum::<f64>() / 120. + 0.9 * at(12.)
}

impl Parameters {
    fn snapshot(&self, r: &[f64], boost: Option<usize>) -> Result<Snapshot, Error> {
        if !matches!(r.len(), 31 | 35)
            || r.iter().enumerate().any(|(i, x)| {
                !x.is_finite()
                    || *x < 0.
                    || *x > 1e8
                    || (!matches!(i, 5 | 7 | 9 | 11) && x.fract() != 0.)
            })
            || (r.len() == 35
                && (r[31..34] != [245829., 220., 13669.]
                    || !matches!(r[34], 1. | 2.)
                    || (r[34] == 1.) != (r[29] == 0.)
                    || (r[34] == 2.) != (r[23] == 0.)))
            || !(r[22] == 0.
                && matches!(r[23], 0. | 318.)
                && matches!(r[24], 0. | 334.)
                && r[25..29] == [0.; 4]
                && matches!(r[29], 0. | 321.)
                && matches!(r[30], 0. | 7983.))
            || [5, 6, 7, 9, 10, 11].iter().any(|i| r[*i] <= 0.)
        {
            return Err(Error::Stats);
        }
        let ids: [u32; 8] = std::array::from_fn(|i| r[14 + i] as u32);
        if ids
            .iter()
            .enumerate()
            .any(|(i, id)| *id == 0 || ids[..i].contains(id))
            || tier::find(72, 1).unwrap().pieces(&ids) >= 2
        {
            return Err(Error::Entry);
        }
        let jade = tier::find(72, 2).unwrap().pieces(&ids);
        let mut raw = [r[0], r[1], r[2] + crate::FURY_FLASK_MASTERY_RATING, r[3]];
        for i in crate::maghar::top_two(raw)? {
            raw[i] += crate::maghar::RATING * 0.5 * crate::maghar::DURATION_MS as f64 / 120000.;
        }
        if r[29] > 0. {
            raw[1] += self.keeper_haste;
        }
        if r[30] > 0. {
            raw[1] += self.enchant_haste;
        }
        if let Some(i) = boost {
            raw[i] += hunt::RATING;
        }
        let ratings = Ratings::secondary(raw).convert([1.; 4])?;
        let stats = Stats {
            mastery_points: 8. + ratings.mastery_points + self.raid.mastery_points,
            ..Stats::default()
        };
        let Value::Number(Op::Mastery, mastery) = crate::spell(76856)
            .unwrap()
            .effects()
            .next()
            .unwrap()
            .evaluate(stats)?
        else {
            return Err(Error::Stats);
        };
        let power = self.build.power_factor() * (1. + self.raid.attack_power);
        let (_, armor) = self.build.armor_terms(r[13]);
        let s = ((self.strength + r[4] + r[8] + r[12] + armor) * plate_factor(true)).floor();
        let ap = [r[5], r[9]].map(|d| ((s + (6. * d).floor()) * power).round());
        let speed = [r[6], r[10]];
        let white =
            std::array::from_fn(|i| r[7 + 4 * i] * power + (s * power).round() * speed[i] / 6000.);
        Ok(Snapshot {
            ap,
            white,
            speed,
            crit: ratings.crit,
            haste: 1. + ratings.haste,
            mastery: 1. + mastery,
            vers: 1. + ratings.damage_versatility + self.raid.versatility,
            two: jade >= 2,
            four: jade >= 4,
            weapon: r[24] > 0.,
            blade: r[23] > 0.,
        })
    }
}

impl Slayer {
    /// The equipped actor, duration, raid, consumables and loadout must
    /// agree with the calibration, including the equipped weapon pair.
    pub fn from_profile(actor: &str, equipped: &[f64]) -> Result<Self, Error> {
        let mut lines = LEDGER.lines();
        let talents = lines.next().unwrap();
        if !actor
            .lines()
            .any(|s| s.strip_prefix("talents=") == Some(talents))
            || super::controlled::ProbeRace::from_profile(actor)?
                != super::controlled::ProbeRace::MagharOrc
            || !lines
                .next()
                .unwrap()
                .split_whitespace()
                .map(|s| s.parse::<f64>().unwrap())
                .eq(equipped.iter().copied())
        {
            return Err(Error::Entry);
        }
        let rule = Pair::prepare([None, Some(7983)])?
            .haste
            .ok_or(Error::Entry)?;
        let params = Parameters {
            build: Fury(crate::loadout::from_profile(72, actor)?.active),
            raid: Raid {
                skyfury: Skyfury::Full,
                ..Raid::PASSIVES
            }
            .prepare()?
            .0,
            strength: f64::from(Attributes::base(72, MAGHAR_ORC)?.strength)
                + crate::FURY_FOOD_STRENGTH
                + crate::FURY_AUGMENTATION_STRENGTH
                + crate::FURY_POTION_STRENGTH * crate::FURY_POTION_DURATION_MS as f64 / 120000.,
            keeper_haste: mean_keeper(),
            enchant_haste: rule.rating * (1. - (-rule.rate * rule.duration as f64 / 60000.).exp()),
            hunt_share: hunt::Deck::checked(245829, 220, &[13669], Hunt::Raid)?
                .expected_uptime_120s(),
        };
        let reference = params.snapshot(equipped, None)?;
        let terms = lines
            .skip(1)
            .map(|s| {
                let f: Vec<_> = s.split_whitespace().collect();
                Term {
                    id: f[0].parse().unwrap(),
                    rate: f[3].parse().unwrap(),
                    probability: f[4].parse().unwrap(),
                    hit: f[5].parse().unwrap(),
                    crit: f[6].parse().unwrap(),
                }
            })
            .collect();
        Ok(Self {
            params,
            terms,
            reference,
        })
    }

    pub fn dps(&self, row: &[f64]) -> Result<f64, Error> {
        let total = |boost| {
            let b = self.params.snapshot(row, boost)?;
            Ok::<_, Error>(
                self.terms
                    .iter()
                    .map(|term| term.expected(self.reference, b))
                    .sum::<f64>(),
            )
        };
        let normal = total(None)?;
        if row.len() == 31 {
            return Ok(normal);
        }
        let active = crate::HUNT.mastery_share * total(Some(2))?
            + (1. - crate::HUNT.mastery_share) * total(Some(0))?;
        Ok(normal + self.params.hunt_share * (active - normal))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn fixture() -> (String, Vec<f64>) {
        let mut it = LEDGER.lines();
        let text = format!(
            "warrior=ArchiveSlayer\nlevel=90\nrace=maghar_orc\nspec=fury\ntalents={}\n",
            it.next().unwrap()
        );
        (
            text,
            it.next()
                .unwrap()
                .split_whitespace()
                .map(|x| x.parse().unwrap())
                .collect(),
        )
    }

    #[test]
    fn rates_restore_the_anchor_and_ratings_change_the_answer() {
        let (actor, r) = fixture();
        let f = Slayer::from_profile(&actor, &r).unwrap();
        let base = f.dps(&r).unwrap();
        assert!((base - 181677.).abs() < 1.);
        for i in [0, 1, 2, 3, 5, 9, 12, 13] {
            let mut item = r.clone();
            item[i] += 32.;
            let higher = f.dps(&item).unwrap();
            assert!(higher > base);
            assert_eq!(higher, f.dps(&item).unwrap());
            assert!(Slayer::from_profile(&actor, &item).is_err());
        }
    }

    #[test]
    fn require_reviewed_loadout_and_effects() {
        let (actor, mut r) = fixture();
        let f = Slayer::from_profile(&actor, &r).unwrap();
        assert!(Slayer::from_profile(&actor.replace("maghar_orc", "dwarf"), &r).is_err());
        r.extend([245829., 220., 13669., 1.]);
        assert!(f.dps(&r).is_err());
        r[29] = 0.;
        let deck = f.dps(&r).unwrap();
        assert!(deck > f.dps(&r[..31]).unwrap());
        r[32] = 24.;
        assert!(f.dps(&r).is_err());
        r[1] = f64::NAN;
        assert!(f.dps(&r[..31]).is_err());
    }
}
