//! Share draws only when all feedback inputs coincide. Thane permits
//! a constant bolt multiplier. Slayer permits passive Rend, Cyclone and Brutal Finish.
use super::super::{variants::bolt_damage, Grid};
use super::{Fury, ItemStats, Resolution, Storm, Target, Values, Weapon};
use crate::{fury::utility, Error};
use std::{collections::BTreeMap, sync::Arc};

// Conservative equality on the inputs to model_factory. Never use a
// rounded stat, a DPS estimate or a hash alone to establish equivalence.
#[derive(PartialEq, Eq, PartialOrd, Ord)]
pub(super) struct Key {
    level: u8,
    race: u8,
    // Both choices share the same equipment mask, never the same draws.
    elune_day: bool,
    full_plate: bool,
    items: Vec<[u64; 7]>,
    weapons: [[u64; 4]; 2],
    target: [u64; 3],
    rage: Grid,
    bins: u8,
    talents: Vec<(u32, u8)>,
}

impl Key {
    /// Only for the single-target Slayer horizon. Whirlwind grants
    /// exactly the same rage and damage. Rend has no direct hit, no
    /// proc and no APL condition. Bloodborne may store its own expiry
    /// for the extra ticks, but cannot change a different strike.
    /// Culling Cyclone only scales the two Bladestorm hits. All
    /// recipients share the pre-Cyclone component on this target.
    /// Brutal Finish adds only eligible Rampage damage. The shared
    /// calculation tracks the window if any recipient needs it.
    pub(super) fn slayer(mut self) -> Self {
        // phase() has already required Slayer's Dominance and validated
        // the stationary melee priority. Mirror its utility guards here.
        // Storm Bolt and Honed Reflexes stay in the key with Bladestorm.
        let stance = self.talents.iter().any(|&(id, _)| id == 112182);
        let blade = self.talents.iter().any(|&(id, _)| id == 112284);
        self.talents.retain(|&(id, _)| {
            !matches!(id, 137472 | 117383 | 123409)
                && !utility::neutral_in_control(id)
                && !utility::fury_defensive(id)
                && !utility::slayer_utility(id)
                && !utility::inactive_on_list(id, stance, blade)
        });
        // These alternatives use the same crit and reset outcomes. The
        // variable solver evaluates both direct rewards in their original
        // order. The fixed solver rejects Fierce before reaching this key.
        if let Some(slot) = self.talents.iter_mut().find(|t| t.0 == 117384) {
            slot.0 = 123770;
            self.talents.sort_unstable();
        }
        self
    }

    pub fn new(
        build: &Fury,
        race: &str,
        items: &[ItemStats],
        full_plate: bool,
        weapons: [&Weapon; 2],
        target: Target,
        resolution: Resolution,
        no_execute: bool,
    ) -> Result<Self, Error> {
        let mut talents: Vec<_> = build
            .0
            .iter()
            .map(|s| (s.talent().entry, s.rank()))
            // Deep Wounds can only change the priority or the reward
            // of Execute. Both tables must exclude it, including procs.
            .filter(|&(id, _)| id != 136069 && !(id == 136451 && no_execute))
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
            elune_day: race == crate::fury::profile::ELUNE_DAY,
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

// Only for variable Thane pulls, which always start with both cooldowns
// ready. The queue checks Recklessness before Avatar, both are instant
// and both clocks lose the same elapsed time and Anger Management credit.
// A manual grant filling the cap also refreshes the same buff deadline.
// A staggered cooldown start would have to bypass this equivalence.
fn redundant_snap(build: &Fury, clap: bool) -> Result<bool, Error> {
    if build.entry(118833).is_none() {
        return Ok(false);
    }
    if build.entry(112281).is_none() {
        return Ok(true);
    }
    // Validate before choosing a representative without Snap.
    let reck = build.variable_recklessness()?;
    if !clap {
        return Ok(true);
    }
    if build.entry(112285).is_none() || build.entry(117402).is_none() {
        return Ok(false);
    }
    let avatar = build.variable_avatar()?;
    let cap = crate::spell(435615)
        .and_then(|s| s.max_stacks)
        .ok_or(Error::Entry)?;
    Ok(reck.snap_induction
        && reck.cooldown_ms == avatar.cooldown_ms
        && reck.anger == avatar.anger
        && cap > 0
        && u16::from(avatar.storm_charges) >= cap)
}

/// Canonicalize inputs *before* preparing the large strength tables.
/// These removals require the stationary single-target Thane list.
/// Check every build first, even if an earlier key might match it.
pub(super) fn variable_thane(
    plan: &[super::Candidate<'_>],
    workers: usize,
    mode: super::super::TableMode,
) -> Result<Vec<Arc<Storm>>, super::Failure> {
    let mut keys = BTreeMap::new();
    let mut unique = Vec::new();
    let mut order = Vec::with_capacity(plan.len());
    for c in plan {
        c.build.check_variable_thane_talents()?;
        let mut key = Key::new(
            c.build,
            c.race,
            c.items,
            c.full_plate,
            c.weapons,
            c.target,
            c.resolution,
            false,
        )?;
        let stance = c.build.entry(112182).is_some();
        let clap = c.build.entry(112205).is_some();
        let skip_snap = redundant_snap(c.build, clap)?;
        key.talents.retain(|&(id, _)| {
            // Without Clap no charge can be consumed. With Clap, both
            // cooldowns and Bloodthirst can give usable Blast charges.
            !matches!(
                id,
                112284 | 112260 | 136452 | 137487 | 117395 | 118836 | 117414 | 118835
            ) && (clap || !matches!(id, 117394 | 117382))
                && !(skip_snap && id == 118833)
                && !utility::neutral_in_control(id)
                && !utility::fury_defensive(id)
                && !utility::inactive_on_list(id, stance, false)
        });
        // Conductivity can share draws only after proving proportional
        // damage in every phase. Keep its distinct tables until then.
        if let Some(t) = c.build.entry(136069) {
            key.talents.push((136069, t.rank()));
        }
        let index = keys.entry(key).or_insert_with(|| {
            unique.push(*c);
            unique.len() - 1
        });
        order.push(*index);
    }
    let tables: Vec<_> = Storm::thane_tables(&unique, workers, mode)?
        .into_iter()
        .map(Arc::new)
        .collect();
    Ok(order.into_iter().map(|i| Arc::clone(&tables[i])).collect())
}

pub(super) fn multiplier(base: &Storm, variant: &Storm) -> Option<f64> {
    // Equal build inputs can still request different impact schedules.
    if base.phases.up.odyn.map(|c| c.offsets) != variant.phases.up.odyn.map(|c| c.offsets) {
        return None;
    }
    let mut ratio: Option<f64> = None;
    fn bolts(model: &Storm) -> impl Iterator<Item = super::super::LightningStrike> + '_ {
        model
            .phases
            .bolts()
            .chain(model.stacks.iter().flat_map(|t| t.bolts()))
    }
    for (a, b) in bolts(base).zip(bolts(variant)) {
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

/// One input key can admit several incompatible clocks or schedules.
/// Keep the usual single index inline, and try every distinct law before
/// adding another. Indices refer to the append-only, unsorted law list.
#[derive(Default)]
pub(super) struct Representatives<'a>(BTreeMap<&'a Key, (usize, Vec<usize>)>);

impl<'a> Representatives<'a> {
    pub(super) fn find_or_insert(
        &mut self,
        key: &'a Key,
        next: usize,
        mut compatible: impl FnMut(usize) -> Option<f64>,
    ) -> Option<(usize, f64)> {
        let (first, others) = self.0.entry(key).or_insert((next, Vec::new()));
        if *first == next {
            return None;
        }
        for index in std::iter::once(*first).chain(others.iter().copied()) {
            if let Some(scale) = compatible(index) {
                return Some((index, scale));
            }
        }
        others.push(next);
        None
    }
}

pub(super) fn group(models: &[Storm]) -> Vec<Law<'_>> {
    let mut representatives = Representatives::default();
    let mut laws: Vec<Law<'_>> = Vec::new();
    for (index, model) in models.iter().enumerate() {
        if let Some((id, scale)) = representatives
            .find_or_insert(&model.key, laws.len(), |i| multiplier(laws[i].model, model))
        {
            laws[id].outputs.push((index, scale));
            continue;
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

#[cfg(test)]
mod slayer;

#[cfg(test)]
mod tests {
    use super::*;
    use crate::armor::Armor;
    #[test]
    fn touch_of_elune_separates_cache_entries_on_both_branches() {
        let w = Weapon {
            min: 300.,
            max: 420.,
            speed: 3.6,
            dps: 100.,
        };
        for level in [81, 90] {
            let f = Fury::at_level(&[], level).unwrap();
            let key = |race| {
                Key::new(
                    &f,
                    race,
                    &[],
                    true,
                    [&w; 2],
                    Armor::RAID_90.into(),
                    Grid::Exact.into(),
                    false,
                )
                .unwrap()
            };
            assert!(key("night_elf_day") != key("night_elf_night"));
            assert!(key("night_elf_day").slayer() != key("night_elf_night").slayer());
            assert!(key("night_elf_night") == key("night_elf_night"));
        }
    }

    #[test]
    fn only_damage_changes_can_share_the_base_draws() {
        let w = Weapon {
            min: 300.,
            max: 420.,
            speed: 3.6,
            dps: 100.,
        };
        let build = |extras: &[u32], strength: f64, phase, grid| {
            let ids: Vec<_> = [112261, 112265, 112277, 117400, 117402]
                .into_iter()
                .chain(extras.iter().copied())
                .map(|id| (id, 1))
                .collect();
            Fury::new(&ids)
                .unwrap()
                .prepare_hybrid_storm(
                    "pandaren",
                    &[ItemStats {
                        strength,
                        ..Default::default()
                    }],
                    false,
                    [&w; 2],
                    Target {
                        health_pct: phase,
                        armor: Armor::RAID_90,
                    },
                    grid,
                )
                .unwrap()
        };
        let models = [
            build(&[], 1300., 100., Grid::Five),
            build(&[117404], 1300., 100., Grid::Five),
            build(&[136069], 1300., 100., Grid::Five),
            build(&[136069], 1300.1, 100., Grid::Five),
            build(&[136069], 1300., 15., Grid::Five),
            build(&[136069], 1300., 100., Grid::Exact),
            build(&[136069, 117404], 1300., 100., Grid::Five),
        ];
        let laws = group(&models);
        assert_eq!(laws.len(), 5);
        assert_eq!(laws[0].outputs[1].0, 2);
        assert!(laws[0].outputs[1].1 > 1.);
        assert_eq!(laws[1].outputs[1].0, 6);
        for (hp, extra, expected) in [(100., vec![], 1), (15., vec![], 2), (100., vec![112301], 2)]
        {
            let mut active = extra.clone();
            active.push(136451);
            let builds = [
                build(&extra, 1300., hp, Grid::Five),
                build(&active, 1300., hp, Grid::Five),
            ];
            assert_eq!(group(&builds).len(), expected);
        }
    }
}
