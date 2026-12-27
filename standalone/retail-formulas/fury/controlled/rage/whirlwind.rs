//! Fury Whirlwind in Live 12.1. Rage is granted on cast. The six
//! child attacks evaluate target count separately on impact.
use super::{spell, CombatStats, Part};
use crate::fury::{raw, Fury};
use retail_combat::{
    area::Area, pending::Pending, Actor, Error, Event, Kind, Ms, Output, Sink, Window,
};
use std::num::NonZeroUsize;

pub(super) struct Plan {
    pub parts: [Part; 6],
    base: f64,
    per_target: f64,
    cap: usize,
    meat: (usize, f64),
    carving: (usize, f64),
}
impl Plan {
    pub fn prepare(build: &Fury, stats: CombatStats, direct: f64) -> Self {
        let ww = spell(190411).unwrap();
        let parts = std::array::from_fn(|i| {
            let mut part = Part::prepare(&ww.effects[i + 3], i % 2 == 1, stats, direct);
            part.base *= 1. + build.raw(112209, 5) / 100.;
            part
        });
        Self {
            parts,
            base: raw(190411, 1),
            per_target: if build.entry(112298).is_some() {
                raw(190411, 2)
            } else {
                0.
            },
            cap: raw(190411, 3) as usize,
            meat: (
                build.raw(136452, 2) as usize,
                1. + build.raw(136452, 1) / 100.,
            ),
            carving: (
                build.raw(137487, 2) as usize,
                1. + build.raw(137487, 1) / 100.,
            ),
        }
    }
    pub fn rage(&self, n: usize) -> f64 {
        self.base + self.per_target * n.min(self.cap) as f64
    }
    pub fn factor(&self, hits: usize, awake: usize) -> Result<f64, Error> {
        if hits > awake {
            return Err(Error::InvalidTarget);
        }
        let scale = Area {
            soft_cap: NonZeroUsize::new(5),
            full_targets: 0,
            split: false,
            max_enemies: NonZeroUsize::new(20).unwrap(),
        }
        .scale(hits)?;
        // Whirlwind has no exemption for the primary target.
        Ok(scale.at(0) * self.modifier(hits, awake))
    }
    fn modifier(&self, hits: usize, awake: usize) -> f64 {
        let mut factor = 1.;
        if awake >= self.meat.0 {
            factor *= self.meat.1;
        }
        if hits == self.carving.0 {
            factor *= self.carving.1;
        }
        factor
    }
}

/// Isolated direct damage and resource control. No secondary bleeds,
/// melee swings, consumable cleave buff users or other rotation actions.
pub struct WhirlwindCast {
    plan: Plan,
    queue: Pending<usize, 6>,
    critical: f64,
    rage: f64,
}

impl WhirlwindCast {
    pub fn prepare(stats: CombatStats, entries: &[(u32, u8)]) -> Result<Self, crate::Error> {
        if entries
            .iter()
            .any(|&(k, _)| !matches!(k, 112298 | 136452 | 137487))
        {
            return Err(crate::Error::Entry);
        }
        let build = Fury::new(entries)?;
        let direct = super::super::Plan::from_stats(stats)?.direct_factor;
        let plan = Plan::prepare(&build, stats, direct);
        let mut queue = Pending::default();
        for (i, p) in plan.parts.iter().enumerate() {
            queue
                .schedule(p.delay, i)
                .map_err(|_| crate::Error::Entry)?;
        }
        Ok(Self {
            plan,
            queue,
            critical: stats.critical.expected(stats.crit),
            rage: 0.,
        })
    }
    pub fn rage(&self) -> f64 {
        self.rage
    }
}
impl Actor for WhirlwindCast {
    fn step<S: Sink>(
        &mut self,
        now: Ms,
        w: &Window<'_>,
        out: &mut Output<'_, S>,
    ) -> Result<Option<Ms>, Error> {
        let targets = &w.phase.enemies;
        if now == 0 {
            if targets.is_empty() || !w.phase.in_melee {
                return Err(Error::Unsupported);
            }
            self.rage = self.plan.rage(targets.len());
        }
        while let Some(i) = self.queue.pop_due(now)? {
            if targets.is_empty() || !w.phase.in_melee {
                continue;
            }
            let n = targets.len();
            let p = &self.plan.parts[i];
            let base = p.base * self.critical * self.plan.factor(n, n)?;
            for &target in targets {
                out.emit(Event {
                    source: 0,
                    target,
                    spell: p.id,
                    kind: Kind::Damage,
                    amount: base,
                })?;
            }
        }
        Ok(self.queue.next_event())
    }
}

// The original Slayer tree contains Improved Whirlwind. Live 12.1 gives
// three rage plus one per target, capped at five (tests/whirlwind_aoe.csv).
#[test]
fn imported_slayer_keeps_improved_whirlwind() {
    let tree = super::SlayerTalents::from_profile("talents=CgEASWsDSHNyPDXnbxuIhH3ZdDAAAAAAgGDzMmZ2MzMzMDjZmZGzYmlZmxMzMbmZmBAAixy2ALgJYGmAzwGwMDjNAAYmhxYYMYM").unwrap();
    assert!(tree.build.entry(112298).is_some());
    let plan = Plan::prepare(&tree.build, CombatStats::probe(), 1.);
    assert_eq!(plan.rage(1), 4.);
    assert_eq!(plan.rage(5), 8.);
    assert_eq!(plan.rage(10), 8.);
}
