//! Level 90, one prismatic socket per gem. The caller validates item level
//! (80+), socket availability, uniqueness and the profile's active effects.
//! Full item stats already include gem stats. Use the latter only for deltas.
use crate::{critical::CriticalDamage, Error};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Gem {
    pub id: u32,
    pub description: u32,
    pub primary: u16,
    pub armor: u16,
    /// Crit, haste, mastery, versatility.
    pub ratings: [u16; 4],
    pub driver: u32,
}

pub fn gem(id: u32) -> Option<&'static Gem> {
    let table = crate::SOCKETS;
    table.binary_search_by_key(&id, |g| g.id).ok().map(|i| &table[i])
}

#[derive(Default, Debug, Clone, Copy, PartialEq, Eq)]
pub struct Composition {
    /// Garnet, Peridot, Amethyst, Lapis in secondary stat order.
    pub counts: [u16; 4],
    powerful: bool,
    pub requires_simulation: bool,
}

impl Composition {
    pub fn add(&mut self, id: u32) -> Result<(), Error> {
        // SimC uses zero for an unoccupied socket.
        if id == 0 {
            return Ok(());
        }
        let row = gem(id).ok_or(Error::Entry)?;
        match row.driver {
            0 => (),
            1258209 if !self.powerful => self.powerful = true,
            1258209 => return Err(Error::Entry),
            // Preserve mana, PvP and other conditional spells for native resolution.
            _ => self.requires_simulation = true,
        }
        let index = match row.description {
            14276 => 0,
            14262 => 1,
            14278 => 2,
            14277 => 3,
            0 | 14118 => return Ok(()),
            _ => return Err(Error::Entry),
        };
        let count = &mut self.counts[index];
        *count = count.checked_add(1).ok_or(Error::Overflow)?;
        Ok(())
    }

    pub fn colors(&self) -> u8 {
        self.counts.iter().filter(|&&n| n > 0).count() as u8
    }

    pub fn critical(&self, base: CriticalDamage) -> Result<CriticalDamage, Error> {
        if self.requires_simulation {
            return Err(Error::Entry);
        }
        base.with_diamond(if self.powerful { self.colors() } else { 0 })
    }

    /// The caller applies role and bandolier multipliers separately.
    pub fn color_multiplier(&self, driver: u32) -> Result<f64, Error> {
        match driver {
            1251906 | 1251815 => Ok(1.0 + f64::from(self.colors()) * 0.01),
            _ => Err(Error::Entry),
        }
    }

    /// Signet of Azerothian Blessings uses multiplicities, unlike the diamond.
    pub fn signet_multipliers(&self) -> [f64; 4] {
        self.counts.map(|n| 1.0 + f64::from(n) * 0.01)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn all_gems_and_drivers_are_accounted_for() {
        assert_eq!(crate::SOCKETS.len(), 75);
        for row in crate::SOCKETS {
            assert_eq!(gem(row.id), Some(row));
            let mut composition = Composition::default();
            composition.add(row.id).unwrap();
            assert_eq!(composition.colors(), u8::from(row.id <= 240918));
            assert_eq!(composition.requires_simulation, matches!(row.id, 240968 | 240969 | 241142..=241144));
        }
        let stoic = gem(240971).unwrap();
        assert_eq!((stoic.primary, stoic.armor), (23, 13));
        assert!(gem(240919).is_none());
    }

    #[test]
    fn distinct_and_repeated_colors_are_separate() {
        let mut gems = Composition::default();
        for id in [0, 240966, 240900, 240902, 240916, 240906, 240892] {
            gems.add(id).unwrap();
        }
        assert_eq!(gems.counts, [1, 1, 2, 1]);
        assert_eq!(gems.signet_multipliers(), [1.01, 1.01, 1.02, 1.01]);
        assert_eq!(gems.color_multiplier(1251906), Ok(1.04));
        assert_eq!(gems.color_multiplier(1251815), Ok(1.04));
        assert_eq!(gems.critical(CriticalDamage::default()).unwrap().bonus(), 1.012);
        assert!(gems.add(240967).is_err());
        assert!(gems.add(999999).is_err());
        assert!(CriticalDamage::default().with_diamond(5).is_err());
        gems.add(241142).unwrap();
        assert!(gems.critical(CriticalDamage::default()).is_err());
    }
}

/// Resolve hybrid stats once per specialization and active talent selection.
/// This is the change before attribute multipliers, rounding and procs.
pub struct SocketPolicy {
    pub primary: crate::roster::Primary,
    keep_armor: bool,
    strength_per_armor: f64,
}

impl SocketPolicy {
    pub fn new(spec: u16, active: &[crate::Selected]) -> Result<Self, Error> {
        let blueprint = crate::roster::get(spec)?;
        let mut strength_per_armor = 0.0;
        for node in active {
            if !node.talent().specs.contains(&spec) {
                return Err(Error::Spec);
            }
            if node.talent().entry == 112233 {
                let index = if spec == 73 { 3 } else { 2 };
                strength_per_armor = node.effects()
                    .find(|bound| bound.effect.index == index)
                    .ok_or(Error::Entry)?
                    .raw() / 100.0;
            }
        }
        Ok(Self {
            primary: blueprint.primary,
            keep_armor: matches!(spec, 71 | 72 | 73 | 66 | 250 | 268 | 104 | 581),
            strength_per_armor,
        })
    }

    pub fn bonus_armor(&self, gem: &Gem) -> u16 {
        if self.keep_armor { gem.armor } else { 0 }
    }

    /// Supply the change in composite armor after other armor modifiers.
    /// Protection also has strength-dependent armor and needs its own solver.
    pub fn primary_delta(&self, gem: &Gem, composite_armor_delta: f64) -> Result<f64, Error> {
        if !composite_armor_delta.is_finite() {
            return Err(Error::Stats);
        }
        Ok(f64::from(gem.primary) + composite_armor_delta * self.strength_per_armor)
    }
}

#[test]
fn armor_conversion_observes_spec_and_talent_rank() {
    let gem = gem(240971).unwrap();
    assert_eq!(crate::ROSTER.len(), 40);
    for row in crate::ROSTER {
        let policy = SocketPolicy::new(row.id, &[]).unwrap();
        let tank = row.role == crate::roster::Role::Tank;
        let armor = if tank || matches!(row.id, 71 | 72) { 13 } else { 0 };
        assert_eq!(policy.bonus_armor(gem), armor);
        assert_eq!(policy.primary_delta(gem, f64::from(armor)), Ok(23.0));
    }
    for (spec, rank, expected) in [(72, 1, 23.65), (72, 2, 24.3), (73, 2, 23.52)] {
        let talents = crate::select(spec, &[(112233, rank)]).unwrap();
        let policy = SocketPolicy::new(spec, &talents).unwrap();
        assert_eq!(policy.primary_delta(gem, 13.0), Ok(expected));
        assert!(SocketPolicy::new(251, &talents).is_err());
    }
}
