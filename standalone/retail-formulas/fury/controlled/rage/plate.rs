//! Single-target plate control with static stats and two equipped weapons.
//! Passive modifiers are resolved before starting any trajectory.
use super::{spell, CombatStats, RagePlan, SlayerTalents, Weapon};
use crate::{tier, trinkets::keeper, Error, Spell};

/// Eight plate slot IDs, ordered head, shoulders, chest, wrists, hands,
/// waist, legs and feet. Only known static stats may be supplied. The
/// caller must separately exclude unsupported non-tier item effects.
pub struct PlateSlots(pub [u32; 8]);

impl PlateSlots {
    fn validate(&self) -> Result<(), Error> {
        let ids = self.0;
        if ids
            .iter()
            .enumerate()
            .any(|(i, id)| *id == 0 || ids[..i].contains(id))
        {
            return Err(Error::Entry);
        }
        Ok(())
    }

    /// Canonical plate identity *after* allocation and effect resolution.
    /// Callers must also compare all aggregate stats, weapons and effects.
    /// Preserve any ID used to check a proc host, even on invalid inputs.
    pub fn combat_ids(&self, effects: EquipmentEffects) -> Result<[u32; 8], Error> {
        self.validate()?;
        let sets = [
            tier::find(72, 1).ok_or(Error::Entry)?,
            tier::find(72, 2).ok_or(Error::Entry)?,
        ];
        Ok(std::array::from_fn(|i| {
            let id = self.0[i];
            let checked = match i {
                0 => effects.mid2.is_some(),
                3 => effects.arcanoweave_level.is_some(),
                4 => effects.voidclaw_level.is_some(),
                6 => effects.mid2.is_some() || effects.venomcursed.legs,
                _ => false,
            };
            if checked || sets.iter().any(|t| t.items.contains(&id)) {
                id
            } else {
                0
            }
        }))
    }
}

impl SlayerTalents {
    pub fn prepare_with_plate(
        &self,
        stats: CombatStats,
        ap: f64,
        weapons: [Weapon; 2],
        armor: f64,
        slots: PlateSlots,
    ) -> Result<RagePlan, Error> {
        let ids = slots.0;
        slots.validate()?;
        let jade = tier::find(72, 2).ok_or(Error::Entry)?.active(&ids)?;
        let bonuses = tier::find(72, 1).ok_or(Error::Entry)?.active(&ids)?;
        let mut plan = self.prepare_stats(stats, ap, weapons, armor, true)?;
        plan.apply_tier(bonuses)?;
        plan.apply_jade(jade)?;
        Ok(plan)
    }
}

fn multiplier(bonus: &'static Spell, id: u32, periodic: bool) -> Result<f64, Error> {
    let target = spell(id).ok_or(Error::Entry)?;
    bonus
        .effects()
        .find_map(|e| e.amount_factor(target, periodic))
        .ok_or(Error::Entry)
}

impl RagePlan {
    fn apply_jade(&mut self, bonuses: [Option<&'static Spell>; 2]) -> Result<(), Error> {
        let Some(two) = bonuses[0] else {
            return Ok(());
        };
        let rules = &mut self.common.abandon.as_mut().ok_or(Error::Entry)?.jade;
        let value = |bonus: &'static Spell, index: u16| {
            bonus
                .effects()
                .find(|e| e.effect.index == index)
                .map(|e| e.raw())
                .ok_or(Error::Entry)
        };
        rules.extension = value(two, 2)? as u64;
        rules.extensions = value(two, 3)? as u8;
        if let Some(four) = bonuses[1] {
            rules.crit = value(four, 2)? / 100.;
            rules.stacks = value(four, 3)? as u8;
        }
        for (i, (id, row)) in crate::fury::StrikePlan::IDS
            .into_iter()
            .zip(&mut self.common.strikes.damage)
            .enumerate()
        {
            let bonus = if i < 2 { bonuses[1] } else { Some(two) };
            if let Some(b) = bonus {
                let factor = multiplier(b, id, false)?;
                for amount in row {
                    *amount *= factor;
                }
            }
        }
        Ok(())
    }
    fn apply_tier(&mut self, bonuses: [Option<&'static Spell>; 2]) -> Result<(), Error> {
        if let Some(two) = bonuses[0] {
            for part in &mut self.parts {
                part.base *= multiplier(two, part.id, false)?;
            }
        }
        if let Some(odyn) = &mut self.odyn {
            for bonus in bonuses.into_iter().flatten() {
                for part in &mut odyn.hits {
                    part.base *= multiplier(bonus, part.id, false)?;
                }
                let tick = multiplier(bonus, odyn.hits[0].id, true)?;
                for amount in &mut odyn.bleed.tick {
                    *amount *= tick;
                }
            }
            if let Some(four) = bonuses[1] {
                // sc_warrior.cpp uses effectN(1).time_value() once on
                // Rampage execution, not on each child impact.
                let ms = four
                    .effects()
                    .find(|e| e.effect.index == 1)
                    .ok_or(Error::Entry)?
                    .raw();
                if ms <= 0. || ms.fract() != 0. || ms >= odyn.cooldown as f64 {
                    return Err(Error::Entry);
                }
                odyn.rampage_reduction = ms as u64;
            }
        }
        Ok(())
    }
}

pub(super) struct Glove {
    pub rate: f64,
    pub damage: f64,
}

impl SlayerTalents {
    /// Explicit opt-in because the stat-only control retains the original item ID.
    pub fn prepare_with_voidclaw(
        &self,
        stats: CombatStats,
        ap: f64,
        weapons: [Weapon; 2],
        armor: f64,
        slots: PlateSlots,
        level: u32,
    ) -> Result<RagePlan, Error> {
        self.prepare_with_effects(
            stats,
            ap,
            weapons,
            armor,
            slots,
            EquipmentEffects {
                voidclaw_level: Some(level),
                ..Default::default()
            },
        )
    }
    pub fn prepare_with_raid(
        &self,
        stats: CombatStats,
        ap: f64,
        weapons: [Weapon; 2],
        armor: f64,
        slots: PlateSlots,
        effects: EquipmentEffects,
        raid: crate::raid::Raid,
    ) -> Result<RagePlan, Error> {
        if effects.hunt_deck.is_some()
            && !(raid.battle_shout
                && raid.mark_of_the_wild
                && raid.mystic_touch
                && raid.hunters_mark
                && raid.chaos_brand
                && matches!(raid.skyfury, crate::raid::Skyfury::Full)
                && raid.bloodlust.is_some_and(|b| b.start() == 0))
        {
            return Err(Error::Entry);
        }
        if self.area_probe && raid.hunters_mark {
            // Secondary enemies must not inherit the primary target's mark.
            return Err(Error::Entry);
        }
        let (bonuses, vulnerability) = raid.prepare()?;
        let mut stats = stats;
        stats.versatility += bonuses.versatility - stats.raid_bonuses.versatility;
        stats.mastery_points += bonuses.mastery_points - stats.raid_bonuses.mastery_points;
        stats.raid_bonuses = bonuses;
        let mut plan = self.prepare_with_effects(stats, ap, weapons, armor, slots, effects)?;
        plan.vulnerability = vulnerability;
        plan.extra_swings = raid.skyfury.repeats()?;
        if let Some(b) = raid.bloodlust {
            plan.speed
                .as_mut()
                .ok_or(Error::Entry)?
                .add_bloodlust(b, weapons, &self.build);
        }
        Ok(plan)
    }

    pub fn prepare_with_effects(
        &self,
        stats: CombatStats,
        ap: f64,
        weapons: [Weapon; 2],
        armor: f64,
        slots: PlateSlots,
        effects: EquipmentEffects,
    ) -> Result<RagePlan, Error> {
        let ids = slots.0;
        let mut stats = stats;
        stats.critical = stats.critical.with_rings(effects.ring_enchants)?;
        let native = effects.mid2.is_some();
        if native {
            if ids[6] != 271878
                || ids[0] != 271456
                || effects.ritual_level != Some(331)
                || effects.arcanoweave_level != Some(331)
            {
                return Err(Error::Entry);
            }
            stats.critical = stats.critical.with_diamond(4)?;
        }
        let mut plan = self.prepare_with_plate(stats, ap, weapons, armor, slots)?;
        let sources = if native {
            crate::mid2::Venomcursed::BOTH
        } else {
            effects.venomcursed
        };
        if (native && effects.venomcursed.active()) || (sources.legs && ids[6] != 271878) {
            return Err(Error::Entry);
        }
        let venom = sources.active();
        plan.mid2 = venom.then_some((effects.mid2.unwrap_or(false), sources));
        plan.rune_factor = 1. + stats.versatility;
        let lining = if effects.arcanoweave_level == Some(331) {
            f64::from(crate::MID2.lining)
        } else {
            crate::ARCANOWEAVE.4
        };
        if effects.opening_potion {
            if effects.trinkets.iter().any(Option::is_some) || native || self.area_probe {
                return Err(Error::Entry);
            }
            plan.potion = Some(OpeningPotion::prepare(
                plan.berserk.as_ref().ok_or(Error::Entry)?,
                effects.ulatek_level.is_some(),
                effects.arcanoweave_level.map(|_| lining),
            ));
        }
        if let Some(level) = effects.ulatek_level {
            let u = &crate::ULATEK;
            if level != u.level
                || effects.trinkets.iter().any(Option::is_some)
                || plan.speed.is_none()
            {
                return Err(Error::Entry);
            }
            let curve = plan.berserk.as_ref().ok_or(Error::Entry)?;
            plan.ulatek = Some(UlatekProfile {
                damage: u.damage * (1. - stats.armor_reduction) * (1. + stats.versatility),
                scales: (0..=(if effects.arcanoweave_level.is_some() {
                    2 * u.cap + 1
                } else {
                    u.cap
                }))
                    .map(|i| {
                        curve.with_strength(
                            (u.strength(i % (u.cap + 1)) + if i > u.cap { lining } else { 0. })
                                * crate::fury::equipped::plate_factor(true),
                        )
                    })
                    .collect(),
            });
        }
        if effects.venomfang_level.is_some() || effects.guillotine_level.is_some() {
            if plan.speed.is_none()
                || (effects.guillotine_level.is_some()
                    && effects.trinkets.iter().all(Option::is_some))
            {
                return Err(Error::Entry);
            }
            plan.zuljan = Some(crate::zuljan::Equipped::prepare(
                effects.venomfang_level,
                effects.guillotine_level,
                1. - stats.armor_reduction,
                1. + stats.versatility,
            )?);
        }
        if effects.hunt_deck.is_some()
            && (!effects.opening_potion
                || !matches!(
                    stats.rating_source,
                    Some((_, super::super::ProbeRace::MagharOrc))
                )
                || effects.hunt.is_some()
                || effects.mid2.is_some()
                || effects.ulatek_level.is_some()
                || effects.arcanoweave_level.is_some()
                || effects.voidclaw_level.is_some()
                || effects.ring_enchants != [None, None]
                || effects.weapon_enchants != [None, Some(7983)]
                || effects.guillotine_level.is_some_and(|l| l != 318)
                || effects.venomfang_level != Some(334)
                || self.area_probe)
        {
            return Err(Error::Entry);
        }
        let rite = crate::RITE.amount(effects.weapon_enchants)?;
        let ritual = effects.ritual_level.is_some();
        if let Some(level) = effects.keeper_level {
            // The checked Focus configuration allows a rating enchant and
            // Guillotine. Other combinations need additional independent axes.
            if level != keeper::LEVEL
                || plan.speed.is_none()
                || venom
                || ritual
                || rite.is_some()
                || effects.ulatek_level.is_some()
                || effects.trinkets.iter().any(Option::is_some)
                || effects.hunt.is_some()
                || self.area_probe
            {
                return Err(Error::Entry);
            }
            plan.keeper = true;
        }
        if let Some((raw, super::super::ProbeRace::MagharOrc)) = stats.rating_source {
            // Other rating drivers can change the leading two at cast time.
            // Keep these combinations on the native path until validated.
            if plan.speed.is_none()
                || venom
                || ritual
                || rite.is_some()
                || effects.hunt.is_some()
                || effects.trinkets.iter().any(Option::is_some)
                || self.area_probe
            {
                return Err(Error::Entry);
            }
            plan.ancestral = Some(Ancestral {
                choices: crate::maghar::top_two(raw)?,
                crit: boost(stats, 0, crate::maghar::RATING)?.crit - stats.crit,
                versatility: (1. + boost(stats, 3, crate::maghar::RATING)?.versatility)
                    / (1. + stats.versatility),
            });
        }
        let rules = if rite.is_some() || ritual || venom {
            if effects.hunt.is_some()
                || effects.trinkets.iter().any(Option::is_some)
                || effects.ritual_level.is_some_and(|l| l != 331)
                || (rite.is_none() && effects.weapon_enchants.iter().any(Option::is_some))
            {
                return Err(Error::Entry);
            }
            let amount = rite.unwrap_or(0.);
            let mut crit = [0.; 24];
            let mut vers = [1.; 24];
            for mask in 1..if venom { 24 } else { 4 } {
                let add = if mask & 1 != 0 { amount } else { 0. }
                    + if mask & 2 != 0 {
                        crate::RITUAL.rating
                    } else {
                        0.
                    };
                crit[mask] =
                    boost(stats, 0, add + crate::mid2::delta(0, mask / 4))?.crit - stats.crit;
                vers[mask] = (1.
                    + boost(stats, 3, add + crate::mid2::delta(3, mask / 4))?.versatility)
                    / (1. + stats.versatility);
            }
            plan.rite = Some(RiteProfile {
                ratings: stats.rating_source.ok_or(Error::Stats)?.0,
                amount,
                crit,
                vers,
                ritual,
            });
            crate::enchants::Pair::default()
        } else {
            crate::enchants::Pair::prepare(effects.weapon_enchants)?
        };
        plan.hunt = effects.hunt.or_else(|| effects.hunt_deck.map(|d| d.mode()));
        plan.hunt_deck = effects.hunt_deck.is_some();
        // Low bit is the mastery enchant. Hunt grants either mastery (2) or crit (4).
        let profiles = match plan.mid2 {
            None if plan.hunt_deck => 22,
            None => 6,
            Some((false, _)) => 24,
            Some((true, _)) => 24 * (crate::MID2.cap + 1),
        };
        plan.rating_profiles.resize_with(profiles - 1, || None);
        for slot in 1..profiles {
            let mask = if venom { slot % 4 } else { slot };
            let mut active = stats;
            if mask & 1 != 0 {
                let Some(amount) = rite.or_else(|| rules.mastery.map(|r| r.rating)) else {
                    continue;
                };
                active = boost(active, 2, amount)?;
            }
            if plan.hunt_deck {
                // Bits 2/4 select Ancestral mastery/crit. Bits 8/16 select
                // Hunt mastery/crit. The archived haste enchant runs on a
                // separate clock. Bit 1 is reserved for mastery enchants.
                let choices = &plan.ancestral.as_ref().ok_or(Error::Entry)?.choices;
                match mask & 6 {
                    0 => (),
                    2 if choices.contains(&2) => active = boost(active, 2, crate::maghar::RATING)?,
                    4 if choices.contains(&0) => active = boost(active, 0, crate::maghar::RATING)?,
                    _ => continue,
                }
                if mask & 24 != 0 {
                    active = boost(
                        active,
                        if mask & 8 != 0 { 2 } else { 0 },
                        crate::trinkets::hunt::RATING,
                    )?;
                }
            } else if mask >= 2 && plan.ancestral.is_some() {
                if mask > 3 || !plan.ancestral.as_ref().unwrap().choices.contains(&2) {
                    continue;
                }
                active = boost(active, 2, crate::maghar::RATING)?;
            } else if mask >= 2 && ritual {
                if mask > 3 {
                    continue;
                }
                active = boost(active, 2, crate::RITUAL.rating)?;
            } else if mask >= 2 {
                if effects.hunt.is_none() {
                    continue;
                }
                active = boost(
                    active,
                    if mask & 2 != 0 { 2 } else { 0 },
                    crate::HUNT.rating,
                )?;
            }
            if venom {
                active = boost(active, 2, crate::mid2::delta(2, slot / 4))?;
            }
            let bonus = self.prepare_with_plate(active, ap, weapons, armor, PlateSlots(ids))?;
            plan.rating_profiles[slot - 1] = Some(Box::new(RatingProfile {
                common: bonus.common,
                mastery: bonus.mastery,
                bleeds: bonus.bleeds,
                odyn: bonus.odyn,
            }));
        }
        let haste = rite.or_else(|| rules.haste.map(|r| r.rating));
        // For each resolved gear state prepare haste both with and without
        // a weapon proc. Speed changes then need only a table lookup.
        let gear_states = if plan.keeper {
            keeper::CAP + 1
        } else if venom {
            6
        } else {
            1
        };
        let haste_choices = if plan
            .ancestral
            .as_ref()
            .is_some_and(|a| a.choices.contains(&1))
        {
            2
        } else {
            1
        };
        for mask in 1..4 * gear_states * haste_choices {
            if (mask & 1 != 0 && haste.is_none()) || (mask & 2 != 0 && !ritual) {
                continue;
            }
            let amount = if mask & 1 != 0 { haste.unwrap() } else { 0. }
                + if mask & 2 != 0 {
                    crate::RITUAL.rating
                } else {
                    0.
                };
            let index = mask / 4;
            let source = index % gear_states;
            let gear = if plan.keeper {
                keeper::rating(source)
            } else {
                crate::mid2::delta(1, source)
            } + if index >= gear_states {
                crate::maghar::RATING
            } else {
                0.
            };
            let mut faster = boost(stats, 1, amount + gear)?;
            if self.build.entry(112224).is_some() {
                faster.haste = (1. + faster.haste) * (1. + self.build.raw(112224, 1) / 100.) - 1.;
            }
            let speed = plan.speed.as_mut().ok_or(Error::Entry)?;
            if mask == 4 {
                speed.gear_offset = speed.clocks.len();
            }
            if mask == 1 {
                speed.enchant_offset = speed.clocks.len();
            }
            if mask == 2 {
                speed.ritual_offset = speed.clocks.len();
            }
            speed
                .clocks
                .extend(super::speed::Plan::prepare(faster, weapons, &self.build)?.clocks);
        }
        plan.enchants = rules;
        if let Some(level) = effects.arcanoweave_level {
            let (id, cached, rate, duration, _) = crate::ARCANOWEAVE;
            let primary = lining;
            if level == 331 && effects.trinkets.iter().any(Option::is_some) {
                return Err(Error::Entry);
            }
            if ids[3] != id || (level != cached && level != 331) {
                return Err(Error::Entry);
            }
            let scales = plan
                .berserk
                .as_ref()
                .ok_or(Error::Entry)?
                .with_strength(primary * crate::fury::equipped::plate_factor(true));
            plan.lining = Some(Lining {
                scales,
                rate,
                duration,
            });
        }
        for key in effects.trinkets.into_iter().flatten() {
            if key == (crate::HEART.id, crate::HEART.level) && plan.heart.is_none() {
                // Keep crit independent from damage tables. The raw rating
                // curve depends on whether Hunt already granted crit.
                let mut deltas = [Vec::new(), Vec::new()];
                for (i, row) in deltas.iter_mut().enumerate() {
                    let base = boost(stats, 0, i as f64 * crate::HUNT.rating)?;
                    for n in 0..=(crate::HEART.duration / 1000) as usize {
                        row.push(boost(base, 0, crate::trinkets::Heart::crit(n))?.crit - base.crit);
                    }
                }
                plan.heart = Some(deltas);
            } else if key == (crate::GAZE.id, crate::GAZE.level) && plan.gaze.is_none() {
                let curve = plan.berserk.as_ref().ok_or(Error::Entry)?;
                let lining = if plan.lining.is_some() {
                    crate::ARCANOWEAVE.4
                } else {
                    0.
                };
                let mut tables = Vec::new();
                for stacks in 1..=crate::ESSENCE_CAP {
                    for extra in [0., lining] {
                        tables.push(curve.with_strength(
                            (crate::trinkets::Gaze::strength(stacks) + extra)
                                * crate::fury::equipped::plate_factor(true),
                        ));
                    }
                }
                plan.gaze = Some(tables);
            } else {
                return Err(Error::Entry);
            }
        }
        if let Some(level) = effects.voidclaw_level {
            let (id, cached_level, rate, damage) = crate::VOIDCLAW;
            if ids[4] != id || level != cached_level {
                return Err(Error::Entry);
            }
            if plan.speed.is_none() {
                return Err(Error::Entry);
            }
            plan.glove = Some(Glove {
                rate,
                damage: damage * (1. + stats.versatility),
            });
        }
        Ok(plan)
    }
}

/// Optional on-use/equip effects must be explicitly decoded from the item.
#[derive(Clone, Copy, Default, PartialEq, Eq, Hash)]
pub struct EquipmentEffects {
    pub mid2: Option<bool>,
    pub venomcursed: crate::mid2::Venomcursed,
    pub opening_potion: bool,
    pub ulatek_level: Option<u32>,
    pub keeper_level: Option<u32>,
    pub ritual_level: Option<u32>,
    pub venomfang_level: Option<u32>,
    pub guillotine_level: Option<u32>,
    pub trinkets: [Option<(u32, u32)>; 2],
    pub ring_enchants: [Option<u32>; 2],
    pub hunt: Option<crate::enchants::Hunt>,
    pub hunt_deck: Option<crate::trinkets::hunt::Deck>,
    pub weapon_enchants: [Option<u32>; 2],
    pub voidclaw_level: Option<u32>,
    pub arcanoweave_level: Option<u32>,
}

pub(super) struct Lining {
    pub scales: Vec<super::berserk::Scale>,
    pub rate: f64,
    pub duration: u64,
}

pub(super) struct Insight {
    clock: retail_combat::rppm::RealPpm,
    rng: super::Stream,
    pub end: u64,
    pub starts: u32,
    pub refreshes: u32,
    pub uptime: u64,
}
impl Insight {
    pub fn new(seed: u64, trial: u64) -> Self {
        Self {
            clock: Default::default(),
            rng: super::Stream::new(seed ^ 0x415243414e45574d, trial),
            end: 0,
            starts: 0,
            refreshes: 0,
            uptime: 0,
        }
    }
    pub fn finish(
        &mut self,
        rule: &Lining,
        now: u64,
        until: u64,
        eligible: bool,
    ) -> Result<(), retail_combat::Error> {
        // All callbacks at one timestamp share a single RPPM opportunity.
        if eligible
            && self
                .clock
                .attempt(now, rule.rate, 0, true, |p| self.rng.roll(p))?
        {
            if now < self.end {
                self.refreshes += 1;
            } else {
                self.starts += 1;
            }
            self.end = now + rule.duration;
        }
        self.uptime += until.min(self.end).saturating_sub(now);
        Ok(())
    }
}

pub(super) struct RatingProfile {
    pub common: super::Plan,
    pub mastery: f64,
    pub bleeds: super::bleeds::Plan,
    pub odyn: Option<super::odyn::Plan>,
}

// Reconvert after adding the proc to raw ratings. A fixed percentage
// would cross rating curve breakpoints incorrectly.
fn boost(stats: CombatStats, index: usize, amount: f64) -> Result<CombatStats, Error> {
    let (mut ratings, race) = stats.rating_source.ok_or(Error::Stats)?;
    // A temporary penalty can exceed the remaining rating after a swap.
    // SimC clamps below the lower endpoint of the secondary rating curve.
    ratings[index] = (ratings[index] + amount).max(0.);
    let mut boosted = stats.ratings(ratings, race)?;
    boosted.critical = stats.critical;
    Ok(boosted)
}

pub(super) struct Ancestral {
    pub choices: [usize; 2],
    pub crit: f64,
    pub versatility: f64,
}

pub(super) struct RiteProfile {
    pub ratings: [f64; 4],
    pub amount: f64,
    pub crit: [f64; 24],
    pub vers: [f64; 24],
    pub ritual: bool,
}

pub(super) struct UlatekProfile {
    pub damage: f64,
    pub scales: Vec<Vec<super::berserk::Scale>>,
}

#[test]
fn versatility_aura_survives_rating_proc_without_entering_dr() {
    let (mut stats, _) = super::super::ProbeRace::Dwarf
        .stats(400., [0., 0., 0., 1300.], [10.; 2])
        .unwrap();
    let (bonuses, _) = crate::raid::Raid::PASSIVES.prepare().unwrap();
    let direct = boost(stats, 3, 200.).unwrap();
    stats.versatility += bonuses.versatility;
    stats.raid_bonuses = bonuses;
    let buffed = boost(stats, 3, 200.).unwrap();
    assert_eq!(buffed.versatility, direct.versatility + 0.03);
    assert_eq!(buffed.rating_source, direct.rating_source);
}

/// Light's Potential after the opening auto attack and Charge. Only the
/// stationary 120 s control has a checked zero-time Recklessness use.
/// Combine strength sources before flooring and applying AP modifiers.
pub(super) struct OpeningPotion {
    scales: Vec<Vec<super::berserk::Scale>>,
    stride: usize,
}

impl OpeningPotion {
    pub(super) fn prepare(curve: &super::berserk::Plan, ulatek: bool, lining: Option<f64>) -> Self {
        // Column zero is no trinket. Column one is an active trinket
        // with zero additional stacks, which also grants primary stat.
        let stride = if ulatek { crate::ULATEK.cap + 2 } else { 1 };
        let rows = if lining.is_some() { 2 } else { 1 };
        let scales = (0..rows * stride)
            .map(|i| {
                let heart = (i % stride)
                    .checked_sub(1)
                    .map_or(0., |n| crate::ULATEK.strength(n));
                let wrist = if i >= stride { lining.unwrap() } else { 0. };
                curve.with_strength(
                    (crate::FURY_POTION_STRENGTH + heart + wrist)
                        * crate::fury::equipped::plate_factor(true),
                )
            })
            .collect();
        Self { scales, stride }
    }
    pub(super) fn up(now: u64) -> bool {
        now > 0 && now < crate::FURY_POTION_DURATION_MS
    }
    pub(super) fn scale(
        &self,
        stacks: usize,
        heart: Option<usize>,
        wrist: bool,
    ) -> super::berserk::Scale {
        self.scales[usize::from(wrist) * self.stride + heart.map_or(0, |n| n + 1)][stacks]
    }
}

#[test]
fn potion_is_applied_after_charge_and_expires_before_the_next_hit() {
    assert!(!OpeningPotion::up(0));
    assert!(OpeningPotion::up(1));
    assert!(OpeningPotion::up(crate::FURY_POTION_DURATION_MS - 1));
    assert!(!OpeningPotion::up(crate::FURY_POTION_DURATION_MS));
}

#[test]
fn same_stats_may_only_collapse_inert_plate_ids() {
    let ids = [1, 2, 3, 4, 5, 6, 7, 8];
    let mut effects = EquipmentEffects::default();
    let key = |ids, effects| PlateSlots(ids).combat_ids(effects).unwrap();
    assert_eq!(key(ids, effects), [0; 8]);
    assert!(PlateSlots([9; 8]).combat_ids(effects).is_err());
    assert!(PlateSlots([0; 8]).combat_ids(effects).is_err());
    for season in [1, 2] {
        let mut set = ids;
        set[0] = tier::find(72, season).unwrap().items[0];
        assert_ne!(key(ids, effects), key(set, effects));
    }
    effects.venomcursed.legs = true;
    effects.arcanoweave_level = Some(331);
    assert_eq!(key(ids, effects), [0, 0, 0, 4, 0, 0, 7, 0]);
}

#[test]
fn ancestral_call_resolves_updated_top_two_before_building_clocks() {
    use crate::fury::controlled::ProbeRace;
    let build =
        SlayerTalents::from_profile(include_str!("../../../../fury-poc/inputs/MID1.simc")).unwrap();
    let prepare = |ratings| {
        let (stats, ap) = ProbeRace::MagharOrc
            .stats(1000., ratings, [120.; 2])
            .unwrap();
        build
            .prepare_with_effects(
                stats,
                ap,
                [Weapon {
                    speed_ms: 3600,
                    average: 432.,
                }; 2],
                2300.,
                PlateSlots([1, 2, 3, 4, 5, 6, 7, 8]),
                EquipmentEffects {
                    weapon_enchants: [None, Some(7983)],
                    keeper_level: Some(keeper::LEVEL),
                    ..Default::default()
                },
            )
            .unwrap()
    };
    let default = prepare([751., 707., 1161., 309.]);
    let armory = prepare([599., 976., 1174., 181.]);
    assert_eq!(default.ancestral.as_ref().unwrap().choices, [2, 0]);
    assert_eq!(armory.ancestral.as_ref().unwrap().choices, [2, 1]);
    assert_eq!(
        armory.speed.as_ref().unwrap().clocks.len(),
        2 * default.speed.as_ref().unwrap().clocks.len()
    );
    let fight = retail_combat::Encounter::new(vec![retail_combat::Phase {
        duration: 120000,
        enemies: vec![1],
        moving: false,
        in_melee: true,
    }])
    .unwrap();
    let mut rolled = [false; 4];
    for trial in 0..16 {
        let mut fighter = armory.start(8, trial);
        rolled[fighter.ancestral_stat.unwrap()] = true;
        assert!(fight.dps(&mut fighter).unwrap() > 0.);
        assert!(fighter.speed.gear <= keeper::CAP);
    }
    assert_eq!(rolled, [false, true, true, false]);
    assert_eq!(
        default.without_ancestral_call().start(8, 0).ancestral_stat,
        None
    );
}

#[test]
fn hunt_deck_crosses_ancestral_and_enchant_but_rejects_embellishment() {
    use crate::{
        enchants::Hunt,
        fury::controlled::ProbeRace,
        raid::{Bloodlust, Raid, Skyfury},
        trinkets::hunt::Deck,
    };
    let slayer = SlayerTalents::from_profile("talents=CgEASWsDSHNyPDXnbxuIhH3ZdDAAAAAAgGDzMmZ2MzMzMDjZmZGzYmlZmxMzMbmZmBAAixy2ALgJYGmAzwGwMDjNAAYmhxYYMYM").unwrap();
    // Make crit a possible opening choice and cross a diminishing-return tier.
    let (stats, ap) = ProbeRace::MagharOrc
        .stats(1700., [1375., 800., 1420., 120.], [141.94444, 125.69444])
        .unwrap();
    let prepare = |effects| {
        slayer.prepare_with_raid(
            stats,
            ap,
            [511., 452.5].map(|average| Weapon {
                speed_ms: 3600,
                average,
            }),
            2167.,
            PlateSlots([
                271456, 271454, 271459, 272262, 271457, 159442, 271455, 268260,
            ]),
            effects,
            Raid {
                bloodlust: Some(Bloodlust::at(0).unwrap()),
                skyfury: Skyfury::Full,
                ..Raid::PASSIVES
            },
        )
    };
    let config = EquipmentEffects {
        hunt_deck: Some(Deck::checked(245829, 220, &[13669], Hunt::Raid).unwrap()),
        keeper_level: Some(321),
        weapon_enchants: [None, Some(7983)],
        venomfang_level: Some(334),
        opening_potion: true,
        ..Default::default()
    };
    assert!(prepare(EquipmentEffects {
        hunt: Some(Hunt::Raid),
        ..config
    })
    .is_err());
    let plan = prepare(config).unwrap();
    assert_eq!(plan.ancestral.as_ref().unwrap().choices, [2, 0]);
    let mask = 16 + 4;
    let combined = plan.rating_profiles[mask - 1].as_ref().unwrap();
    let expected = boost(stats, 0, crate::maghar::RATING + 140.).unwrap().crit;
    assert!((combined.common.crit - plan.common.crit - (expected - stats.crit)).abs() < 1e-12);
    assert_eq!(combined.mastery, plan.mastery);
    assert!(plan.rating_profiles[mask].is_none());
    let mastery = plan.rating_profiles[8 + 2 - 1].as_ref().unwrap().mastery;
    assert!(mastery > combined.mastery);
    let encounter = retail_combat::Encounter::new(vec![retail_combat::Phase {
        duration: 120000,
        enemies: vec![1],
        moving: false,
        in_melee: true,
    }])
    .unwrap();
    let mut seen = [[false; 3]; 2];
    for trial in 0..64 {
        let mut actor = plan.start(171301, trial);
        assert!(encounter.dps(&mut actor).unwrap() > 0.);
        let (mastery, state) = actor.hunt_proc.unwrap();
        seen[usize::from(mastery)][actor.ancestral_stat.unwrap()] = true;
        assert!(state.starts > 0 && state.uptime <= 120000);
    }
    assert_eq!(seen, [[true, false, true]; 2]);
}
