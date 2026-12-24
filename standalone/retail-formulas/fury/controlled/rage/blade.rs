//! Isolated Bladestorm cast. Use the same tick resolution as the Fury loop.
use super::{slayer, storm, CombatStats, RagePlan};
use retail_combat::{Actor, Error, Event, Kind, Ms, Output, Sink, Unit, Window};
use std::collections::BTreeMap;

pub struct BladeCast {
    blade: storm::Plan,
    hero: slayer::Plan,
    clock: storm::State,
    enemies: BTreeMap<Unit, slayer::Overwhelmed>,
    factor: f64,
    rage: f64,
}

impl BladeCast {
    /// Weapon-only Slayer with Unrelenting Onslaught, Culling Cyclone
    /// and Overwhelming Blades. No pre-existing buffs, swings or rotation.
    pub fn prepare(stats: CombatStats) -> Result<Self, crate::Error> {
        let build =
            RagePlan::control_build(&[(112284, 1), (117417, 1), (117383, 1), (117407, 1)], true)?;
        let direct = super::super::Plan::from_stats(stats)?.direct_factor;
        let blade = storm::Plan::prepare(&build, stats, direct)?.ok_or(crate::Error::Entry)?;
        let hero = slayer::Plan::prepare(&build, stats, direct)?.ok_or(crate::Error::Entry)?;
        let mut clock = storm::State::default();
        clock.cast(&blade, 0, 0).map_err(|_| crate::Error::Entry)?;
        Ok(Self {
            blade,
            hero,
            clock,
            enemies: BTreeMap::new(),
            factor: stats.critical.expected(stats.crit),
            rage: 0.,
        })
    }

    pub fn rage(&self) -> f64 {
        self.rage
    }
}

impl Actor for BladeCast {
    fn step<S: Sink>(
        &mut self,
        now: Ms,
        w: &Window<'_>,
        out: &mut Output<'_, S>,
    ) -> Result<Option<Ms>, Error> {
        let units = &w.phase.enemies;
        let targets = if w.phase.in_melee {
            units.as_slice()
        } else {
            &[]
        };
        self.rage += self.clock.pulse(
            &self.blade,
            now,
            self.factor,
            targets,
            units.len(),
            &mut |target, spell, base| {
                let enemy = self.enemies.entry(target).or_default();
                let amount = base * enemy.target(&self.hero, now);
                out.emit(Event {
                    source: 0,
                    target,
                    kind: Kind::Damage,
                    spell,
                    amount,
                })?;
                if spell == 50622 {
                    enemy.after_hit(&self.hero, now);
                }
                Ok(())
            },
        )?;
        Ok(self.clock.active().then(|| self.clock.next(Ms::MAX)))
    }
}
