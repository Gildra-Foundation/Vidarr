//! Damage-only changes share the stationary law. Each alternate bolt
//! reward is integrated over the *same* distribution as the original hit.
//! No caller can supply a rate, a crit multiplier or a saved distribution.
use super::{
    Branch, Failure, Fury, ItemStats, LightningStrike, Resolution, Reward, RotationRates, Target,
    Weapon, TERMS,
};
use crate::{fury::rampage::HITS, shared_modifier, Error};

#[derive(Clone, Copy, Debug, Default)]
pub struct ThaneBonuses {
    pub strength_of_the_mountain: bool,
    pub conductivity: bool,
    pub flashing_skies: bool,
}

#[derive(Debug)]
pub struct ThaneDamage {
    base: RotationRates,
    mountain: f64,
    bolts: Bolts,
    can_flash: bool,
}

#[derive(Debug)]
pub(super) struct Bolts {
    conductive: f64,
    extra: [f64; 2],
}

impl Bolts {
    pub fn from_rewards(r: &[f64; TERMS]) -> Self {
        Self {
            conductive: r[Reward::ConductiveDps as usize],
            extra: [
                r[Reward::ExtraBoltDps as usize],
                r[Reward::ConductiveExtraBoltDps as usize],
            ],
        }
    }
}

// Comparing the complete record, except for damage, also guards against
// carrying a changed proc, resource or parent modifier into a shared law.
pub(super) fn bolt_damage(base: LightningStrike, other: LightningStrike) -> Result<f64, Error> {
    if (LightningStrike {
        damage: base.damage,
        ..other
    }) != base
    {
        return Err(Error::Entry);
    }
    Ok(other.damage)
}

impl Fury {
    /// Solve a single fixed Thane build without the three optional damage
    /// talents. Gear, target, resources and all other talents are immutable.
    /// Snap Induction can be fixed in the build, never toggled afterwards.
    pub fn thane_damage(
        &self,
        race: &str,
        items: &[ItemStats],
        full_plate: bool,
        weapons: [&Weapon; 2],
        target: impl Into<Target>,
        resolution: impl Into<Resolution>,
    ) -> Result<ThaneDamage, Failure> {
        if [112205, 117400, 117382]
            .iter()
            .any(|id| self.entry(*id).is_none())
            || [117405, 136069, 117394]
                .iter()
                .any(|id| self.entry(*id).is_some())
        {
            return Err(Error::Entry.into());
        }
        let mut entries: Vec<_> = self
            .0
            .iter()
            .map(|t| (t.talent().entry, t.rank()))
            .collect();
        entries.push((136069, 1));
        let conductive = Self::at_level(&entries, self.level())?;
        entries.push((117405, 1));
        let mountain_build = Self::at_level(&entries, self.level())?;
        let talent = mountain_build.entry(117405).ok_or(Error::Entry)?;
        let mountain = shared_modifier(
            &[23881, 335096, HITS[0], HITS[1], HITS[2], HITS[3]],
            |hit| {
                talent
                    .effects()
                    .find(|e| e.effect.index == 4)?
                    .amount_factor(hit, false)
            },
        )?;
        // Flashing Skies conflicts with Snap. Thorim, Burst of Power
        // and Avatar of the Storm give a bolt feedback into the policy.
        let can_flash = [118833, 118834, 117404, 117402]
            .iter()
            .all(|id| self.entry(*id).is_none());
        if can_flash {
            entries.push((117394, 1));
            if Self::at_level(&entries, self.level())?
                .entry(117394)
                .ok_or(Error::Entry)?
                .talent()
                .spell
                != 437079
            {
                return Err(Error::Entry.into());
            }
        }
        let (base, bolts) = self.solve(
            Branch::Thane,
            race,
            items,
            full_plate,
            weapons,
            target.into(),
            resolution.into(),
            Some(&conductive),
        )?;
        Ok(ThaneDamage {
            base,
            mountain,
            bolts,
            can_flash,
        })
    }
}

impl ThaneDamage {
    /// Constant work per selection. Neither probability mass nor rage
    /// can change here. A feedback talent requires a separate solve.
    pub fn rates(&self, bonuses: ThaneBonuses) -> Result<RotationRates, Failure> {
        if bonuses.flashing_skies && !self.can_flash {
            return Err(Failure::UnsupportedTalent(117394));
        }
        let mut rates = self.base.clone();
        if bonuses.strength_of_the_mountain {
            rates.bloodthirst_dps *= self.mountain;
            rates.bloodbath_dps *= self.mountain;
            rates.rampage_dps *= self.mountain;
        }
        if bonuses.conductivity {
            rates.lightning_dps = self.bolts.conductive;
        }
        if bonuses.flashing_skies {
            rates.lightning_dps += self.bolts.extra[usize::from(bonuses.conductivity)];
            rates.blast_lightning_per_second += rates.blast_per_second;
            rates.lightning_per_second += rates.blast_per_second;
        }
        rates.dps = rates.total_damage()?;
        Ok(rates)
    }
}
