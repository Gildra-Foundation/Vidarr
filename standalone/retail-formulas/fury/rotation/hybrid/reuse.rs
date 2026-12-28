//! Share draws only after proving the whole difference is one constant
//! multiplier of Lightning damage. In particular a new proc cannot share
//! this path even when its marginal bolt damage is identical.
use super::super::{variants::bolt_damage, Grid};
use super::{Fury, ItemStats, Resolution, Storm, Target, Values, Weapon};
use crate::Error;
use std::collections::BTreeMap;

// Conservative equality on the inputs to model_factory. Never use a
// rounded stat, a DPS estimate or a hash alone to establish equivalence.
#[derive(PartialEq, Eq, PartialOrd, Ord)]
pub(super) struct Key {
    level: u8,
    race: u8,
    full_plate: bool,
    items: Vec<[u64; 7]>,
    weapons: [[u64; 4]; 2],
    target: [u64; 3],
    rage: Grid,
    bins: u8,
    talents: Vec<(u32, u8)>,
}

impl Key {
    pub fn new(
        build: &Fury,
        race: &str,
        items: &[ItemStats],
        full_plate: bool,
        weapons: [&Weapon; 2],
        target: Target,
        resolution: Resolution,
    ) -> Result<Self, Error> {
        let mut talents: Vec<_> = build
            .0
            .iter()
            .map(|s| (s.talent().entry, s.rank()))
            .filter(|&(id, _)| id != 136069)
            .collect();
        talents.sort_unstable();
        let items = items
            .iter()
            .map(
                |&ItemStats {
                     strength,
                     armor,
                     bonus_armor,
                     ratings: [a, b, c, d],
                 }| [strength, armor, bonus_armor, a, b, c, d].map(f64::to_bits),
            )
            .collect();
        let weapons = weapons.map(
            |&Weapon {
                 min,
                 max,
                 speed,
                 dps,
             }| [min, max, speed, dps].map(f64::to_bits),
        );
        Ok(Self {
            level: build.level(),
            race: build.race_id(race)?,
            full_plate,
            items,
            weapons,
            target: [
                target.armor.effective_armor,
                target.armor.attacker_constant,
                target.health_pct,
            ]
            .map(f64::to_bits),
            rage: resolution.rage,
            bins: resolution.weapon_bins,
            talents,
        })
    }
}

fn multiplier(base: &Storm, variant: &Storm) -> Option<f64> {
    let mut ratio: Option<f64> = None;
    for (a, b) in base.phases.bolts().zip(variant.phases.bolts()) {
        // Check the whole stochastic record in both Enrage and Avatar states.
        let damage = bolt_damage(a, b).ok()?;
        let q = damage / a.damage;
        if !q.is_finite() || q <= 0. || ratio.is_some_and(|r| (r - q).abs() > 1e-12 * r) {
            return None;
        }
        ratio = Some(q);
    }
    ratio
}

pub(super) struct Law<'a> {
    pub model: &'a Storm,
    pub outputs: Vec<(usize, f64)>,
}

pub(super) fn group(models: &[Storm]) -> Vec<Law<'_>> {
    let mut representatives: BTreeMap<&Key, usize> = BTreeMap::new();
    let mut laws: Vec<Law<'_>> = Vec::new();
    for (index, model) in models.iter().enumerate() {
        let &mut id = representatives.entry(&model.key).or_insert(laws.len());
        if let Some(law) = laws.get_mut(id) {
            if let Some(scale) = multiplier(law.model, model) {
                law.outputs.push((index, scale));
                continue;
            }
        }
        laws.push(Law {
            model,
            outputs: vec![(index, 1.)],
        });
    }
    // The first model always leads the first group. The paired reduction
    // sees its original baseline before any other candidate in this batch.
    laws
}

pub(super) fn project(mut total: Values, scale: f64) -> Values {
    if scale != 1. {
        let lightning = total[1];
        total[0] += lightning * (scale - 1.);
        total[1] = lightning * scale;
    }
    total
}
