//! Analytic marginalization of both weapon phases over a decision interval.
//! Each hand's phase is uniform. Equal periods are synchronized. Different
//! periods are treated as independent. Both phases are independent of the
//! incoming state. This preserves unconditional swing rates but drops serial
//! correlations. No swing trajectory is generated.
use super::{
    auto_attacks::{AutoAttacks, Hand, ResultKind},
    rage::Rage,
};
use crate::Error;

#[derive(Clone, Copy)]
struct Weapon {
    period: f64,
    hit: [f64; 2],
    gain: f64,
}

impl Weapon {
    fn new(normal: Hand, active: Hand) -> Result<Self, Error> {
        if normal.interval_seconds != active.interval_seconds {
            return Err(Error::Stats);
        }
        let gain = normal.outcomes[1].rage;
        if [normal, active]
            .iter()
            .flat_map(|h| h.outcomes)
            .filter(|o| o.kind != ResultKind::Miss)
            .any(|o| o.rage != gain)
        {
            return Err(Error::Stats);
        }
        Ok(Self {
            period: normal.interval_seconds,
            gain,
            hit: [normal, active].map(|hand| {
                hand.outcomes
                    .iter()
                    .filter(|o| o.kind != ResultKind::Miss)
                    .map(|o| o.probability)
                    .sum()
            }),
        })
    }
    fn chance(&self, normal: f64, active: f64) -> f64 {
        (self.hit[0] * normal + self.hit[1] * active) / self.period
    }
}

pub(super) struct WeaponWindow {
    hands: [Weapon; 2],
    damage_rate: [f64; 2],
    gains: [Rage; 4],
}

impl WeaponWindow {
    pub(super) fn new(normal: AutoAttacks, active: AutoAttacks) -> Result<Self, Error> {
        let main = Weapon::new(normal.main, active.main)?;
        let off = Weapon::new(normal.off, active.off)?;
        Ok(Self {
            hands: [main, off],
            damage_rate: [normal.dps(), active.dps()],
            gains: [
                Rage::default(),
                Rage::from_points(main.gain)?,
                Rage::from_points(off.gain)?,
                Rage::from_points(main.gain + off.gain)?,
            ],
        })
    }

    /// The compact law assumes at most one swing of either hand in the
    /// interval. It includes a partial Enrage window at the start.
    pub(super) fn terms(
        &self,
        seconds: f64,
        enraged: f64,
    ) -> Result<(f64, [(Rage, f64); 4]), Error> {
        if !seconds.is_finite()
            || seconds <= 0.
            || !(0. ..=seconds).contains(&enraged)
            || self.hands.iter().any(|h| seconds > h.period)
        {
            return Err(Error::Stats);
        }
        let plain = seconds - enraged;
        let [m, o] = self.hands.map(|h| h.chance(plain, enraged));
        let [main, off] = self.hands;
        let p = if main.period == off.period {
            let pair = |k: usize| {
                let (a, b) = (main.hit[k], off.hit[k]);
                [(1. - a) * (1. - b), a * (1. - b), (1. - a) * b, a * b]
            };
            let (n, e) = (pair(0), pair(1));
            let mut p = std::array::from_fn(|i| (plain * n[i] + enraged * e[i]) / main.period);
            p[0] += 1. - seconds / main.period;
            p
        } else {
            [(1. - m) * (1. - o), m * (1. - o), (1. - m) * o, m * o]
        };
        let damage = self.damage_rate[0] * plain + self.damage_rate[1] * enraged;
        Ok((damage, std::array::from_fn(|i| (self.gains[i], p[i]))))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        fury::{auto_attacks::Active, Fury},
        stock::Weapon as Gear,
    };
    #[test]
    fn separate_periods_and_partial_miss_suppression() {
        let f = Fury::new(&[(112272, 1)]).unwrap();
        let stats = f.precombat("dwarf", &[], false).unwrap();
        let a = Gear {
            min: 250.,
            max: 400.,
            speed: 3.6,
            dps: 90.,
        };
        let b = Gear { speed: 2.6, ..a };
        let hands = |enraged| {
            f.auto_attacks(
                "dwarf",
                &stats,
                [&a, &b],
                Active {
                    enraged,
                    ..Default::default()
                },
            )
            .unwrap()
        };
        let w = WeaponWindow::new(hands(false), hands(true)).unwrap();
        let (damage, law) = w.terms(1.5, 0.5).unwrap();
        let expected = hands(false).rage_per_second() + 0.5 * hands(true).rage_per_second();
        let gain = law.iter().map(|(r, p)| r.points() * p).sum::<f64>();
        assert!((gain - expected).abs() < 1e-12);
        assert!((damage - hands(false).dps() - 0.5 * hands(true).dps()).abs() < 1e-10);
        assert!((law[3].1 - (0.81 + 0.5) * (0.81 + 0.5) / (3.6 * 2.6)).abs() < 1e-12);
        assert!(w.terms(2.7, 1.).is_err());
        let synced = |enraged| {
            f.auto_attacks(
                "dwarf",
                &stats,
                [&a, &a],
                Active {
                    enraged,
                    ..Default::default()
                },
            )
            .unwrap()
        };
        let same = WeaponWindow::new(synced(false), synced(true)).unwrap();
        let (_, law) = same.terms(1.5, 0.5).unwrap();
        assert!((law[3].1 - (0.81 * 0.81 + 0.5) / 3.6).abs() < 1e-12);
    }
}
