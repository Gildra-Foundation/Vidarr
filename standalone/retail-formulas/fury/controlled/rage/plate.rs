//! Single-target plate control with static stats and two equipped weapons.
//! Passive modifiers are resolved before starting any trajectory.
use super::{spell, CombatStats, RagePlan, SlayerTalents, Weapon};
use crate::{tier, Error, Spell};

/// Eight plate slot IDs, ordered head, shoulders, chest, wrists, hands,
/// waist, legs and feet. Only known static stats may be supplied. The
/// caller must separately exclude unsupported non-tier item effects.
pub struct PlateSlots(pub [u32; 8]);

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
        if ids
            .iter()
            .enumerate()
            .any(|(i, id)| *id == 0 || ids[..i].contains(id))
        {
            return Err(Error::Entry);
        }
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
        let (id, cached_level, rate, damage) = crate::VOIDCLAW;
        if slots.0[4] != id || level != cached_level {
            return Err(Error::Entry);
        }
        let mut plan = self.prepare_with_plate(stats, ap, weapons, armor, slots)?;
        if plan.speed.is_none() {
            return Err(Error::Entry);
        }
        plan.glove = Some(Glove {
            rate,
            damage: damage * (1. + stats.versatility),
        });
        Ok(plan)
    }
}
