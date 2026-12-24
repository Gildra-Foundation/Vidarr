//! Per-target direct damage scaling in player actions (action.cpp).
//! Compute once per distinct hit count, outside the per-unit loop.
use crate::Error;
use std::num::NonZeroUsize;

#[derive(Clone, Copy)]
pub struct Area {
    pub soft_cap: Option<NonZeroUsize>,
    pub full_targets: usize,
    pub split: bool,
    pub max_enemies: NonZeroUsize,
}

#[derive(Clone, Copy)]
pub struct Scale {
    primary: f64,
    reduced: f64,
    full_targets: usize,
}

impl Area {
    pub fn scale(self, hits: usize) -> Result<Scale, Error> {
        if hits == 0 {
            return Err(Error::Empty);
        }
        let capped = hits.min(self.max_enemies.get());
        let mut primary = capped as f64 / hits as f64;
        if self.split {
            primary /= hits as f64;
        }
        let reduced = if let Some(limit) = self.soft_cap.filter(|n| n.get() < hits) {
            primary * (limit.get() as f64 / capped as f64).sqrt()
        } else {
            primary
        };
        Ok(Scale {
            primary,
            reduced,
            full_targets: self.full_targets,
        })
    }
}

impl Scale {
    pub fn at(self, zero_based: usize) -> f64 {
        if zero_based < self.full_targets {
            self.primary
        } else {
            self.reduced
        }
    }
}

#[test]
fn full_target_exemption_ends_at_global_cap() {
    let mut rule = Area {
        soft_cap: NonZeroUsize::new(8),
        full_targets: 1,
        split: false,
        max_enemies: NonZeroUsize::new(20).unwrap(),
    };
    assert!(matches!(rule.scale(0), Err(Error::Empty)));
    assert_eq!(rule.scale(8).unwrap().at(7), 1.);
    let nine = rule.scale(9).unwrap();
    assert_eq!(nine.at(0), 1.);
    assert_eq!(nine.at(1), (8_f64 / 9.).sqrt());
    let forty = rule.scale(40).unwrap();
    assert_eq!(forty.at(0), 0.5);
    assert_eq!(forty.at(1), 0.5 * (8_f64 / 20.).sqrt());
    rule.split = true;
    rule.soft_cap = None;
    assert_eq!(rule.scale(4).unwrap().at(2), 0.25);
}
