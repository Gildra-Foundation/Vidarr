//! Equipment constraints and spell records for bare items. A spell record
//! describes a trigger, but does not establish how the class handles it.
use crate::{
    market_allocations::{AllocationTables, StatModifiers},
    market_level::{BareBudget, LevelError, LevelInput, LevelTables},
    market_stats::BareItem,
    market_weapon::WeaponTables,
};
use std::collections::HashMap;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct ItemSpell {
    pub id: u32,
    pub trigger: u8,
    pub group: i16,
    pub cooldown_ms: i32,
    pub group_cooldown_ms: i32,
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Equipment {
    pub unique_equipped: bool,
    pub set_id: u32,
    pub profession: u32,
    pub rank: u32,
    /// GemProperties masks in slot order, zero denotes an absent socket.
    pub sockets: [u32; 3],
    pub spells: [Option<ItemSpell>; 5],
}

// Keep this in sync with rotationlab.nativeSocketGemMask.
fn mask(color: i32) -> Option<u32> {
    Some(match color {
        0 => 0,
        1..=6 => 1 << (color - 1),
        7 => 14,
        8..=21 => 1 << (color - 2),
        22 => 0x700000,
        23..=30 => 1 << color,
        _ => return None,
    })
}

// Keep the large five-spell array only for hosts with built-in effects.
struct Template {
    unique_equipped: bool,
    set_id: u16,
    profession: u16,
    rank: u16,
    sockets: [u8; 3],
}
#[derive(Default)]
pub struct GearTables {
    items: HashMap<i32, Template>,
    built_in: HashMap<i32, [Option<ItemSpell>; 5]>,
    effects: HashMap<i32, ItemSpell>,
}

impl GearTables {
    pub fn parse(raw: &str) -> Option<Self> {
        let mut lines = raw.lines();
        if lines.next()? != "gear-v1 12.1.0.69587" {
            return None;
        }
        let mut db = Self {
            items: HashMap::with_capacity(115470),
            effects: HashMap::with_capacity(11039),
            ..Default::default()
        };
        for line in lines {
            let mut f = line.split_whitespace();
            let kind = f.next()?;
            let key: i32 = f.next()?.parse().ok()?;
            if key <= 0 {
                return None;
            }
            match kind {
                "i" => {
                    let mut row = Template {
                        unique_equipped: match f.next()? {
                            "1" => true,
                            "0" => false,
                            _ => return None,
                        },
                        set_id: f.next()?.parse().ok()?,
                        profession: f.next()?.parse().ok()?,
                        rank: f.next()?.parse().ok()?,
                        sockets: [0; 3],
                    };
                    for v in &mut row.sockets {
                        *v = f.next()?.parse().ok()?;
                        mask((*v).into())?;
                    }
                    if !db.effects.is_empty() || db.items.insert(key, row).is_some() {
                        return None;
                    }
                }
                "e" => {
                    let host: i32 = f.next()?.parse().ok()?;
                    let index: usize = f.next()?.parse().ok()?;
                    let effect = ItemSpell {
                        id: f.next()?.parse().ok()?,
                        trigger: f.next()?.parse().ok()?,
                        group: f.next()?.parse().ok()?,
                        cooldown_ms: f.next()?.parse().ok()?,
                        group_cooldown_ms: f.next()?.parse().ok()?,
                    };
                    if effect.id == 0 || db.effects.insert(key, effect).is_some() {
                        return None;
                    }
                    if db.items.contains_key(&host) {
                        let slot = db.built_in.entry(host).or_default().get_mut(index)?;
                        if slot.replace(effect).is_some() {
                            return None;
                        }
                    }
                }
                _ => return None,
            }
            if f.next().is_some() {
                return None;
            }
        }
        (db.items.len() == 115470 && db.effects.len() == 11039).then_some(db)
    }

    fn apply(&self, row: &mut Equipment, kind: i32, a: i32, b: i32) -> Result<(), LevelError> {
        match kind {
            6 => {
                let color = mask(b).filter(|v| *v != 0).ok_or(LevelError::Unsupported)?;
                if !(0..=3).contains(&a) {
                    return Err(LevelError::Unsupported);
                }
                for _ in 0..a {
                    *row.sockets
                        .iter_mut()
                        .find(|x| **x == 0)
                        .ok_or(LevelError::Unsupported)? = color;
                }
            }
            23 => {
                let effect = *self.effects.get(&a).ok_or(LevelError::Unsupported)?;
                *row.spells
                    .iter_mut()
                    .find(|x| x.is_none())
                    .ok_or(LevelError::Unsupported)? = Some(effect);
            }
            _ => (),
        }
        Ok(())
    }

    /// Keep constraints, sockets and spells on the original host, even
    /// when a crafted modifier redirects the source of stat allocations.
    pub fn resolve(
        &self,
        levels: &LevelTables,
        weapons: &WeaponTables,
        stats: &AllocationTables,
        input: LevelInput<'_>,
        mods: StatModifiers,
    ) -> Result<(BareBudget, BareItem, Equipment), LevelError> {
        let template = self.items.get(&input.item).ok_or(LevelError::UnknownItem)?;
        let mut gear = Equipment {
            unique_equipped: template.unique_equipped,
            set_id: template.set_id.into(),
            profession: template.profession.into(),
            rank: template.rank.into(),
            sockets: template
                .sockets
                .map(|v| mask(v.into()).expect("validated socket type")),
            spells: self.built_in.get(&input.item).copied().unwrap_or_default(),
        };
        let (budget, item) = stats.resolve_with(levels, weapons, input, mods, |t, a, b| {
            self.apply(&mut gear, t, a, b)
        })?;
        Ok((budget, item, gear))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn gem_masks_cover_special_and_prismatic_sockets() {
        assert_eq!(mask(7), Some(14));
        assert_eq!(mask(21), Some(0x80000));
        assert_eq!(mask(22), Some(0x700000));
        assert_eq!(mask(30), Some(0x40000000));
        assert_eq!(mask(31), None);
    }
    #[test]
    fn bonus_keeps_existing_slots() {
        let db = GearTables::default();
        let mut row = Equipment {
            sockets: [0, 1, 0],
            ..Default::default()
        };
        db.apply(&mut row, 6, 2, 7).unwrap();
        assert_eq!(row.sockets, [14, 1, 14]);
        assert_eq!(db.apply(&mut row, 6, 1, 7), Err(LevelError::Unsupported));
    }
    #[test]
    fn bonus_effects_fill_first_free_index() {
        let mut db = GearTables::default();
        let spell = ItemSpell {
            id: 42,
            trigger: 1,
            group: 0,
            cooldown_ms: -1,
            group_cooldown_ms: -1,
        };
        db.effects.insert(3, spell);
        let mut row = Equipment::default();
        row.spells[1] = Some(ItemSpell { id: 99, ..spell });
        db.apply(&mut row, 23, 3, 0).unwrap();
        assert_eq!(row.spells[0], Some(spell));
        assert_eq!(row.spells[1].unwrap().id, 99);
        assert!(db.apply(&mut row, 23, 4, 0).is_err());
    }
}
