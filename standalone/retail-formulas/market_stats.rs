//! Bare auction items. Input ratings are scaled and rounded once by the
//! variant resolver. Never pass equipped (already enhanced) stats here.
use crate::hybrid::{socket_bonus, ItemAttributes, NativeConversion};
include!("armor_table.rs");

#[derive(Clone, Copy, Debug)]
pub struct ArmorInput {
    pub level: u32,
    pub quality: u32,
    pub class: u32,
    pub subclass: u32,
    pub inventory: u32,
}

impl ArmorInput {
    /// item_database::armor_value(18428cd). SimC stores floats but multiplies doubles.
    pub fn armor(self) -> Option<u32> {
        let level = self.level.checked_sub(1)? as usize;
        let quality = self.quality as usize;
        if level >= ITEM_ARMOR_TOTAL.len() {
            return None;
        }
        if quality > 5 {
            return Some(0);
        }
        if self.class == 4 && self.subclass == 6 {
            return Some((f64::from(ITEM_ARMOR_SHIELD[level][quality]) + 0.5).floor() as u32);
        }
        let location = match self.inventory {
            20 => 5,
            1 | 3 | 5..=10 | 16 => self.inventory,
            _ => return Some(0),
        };
        if !(1..=4).contains(&self.subclass) {
            return Some(0);
        }
        let kind = (self.subclass - 1) as usize;
        let base = f64::from(ITEM_ARMOR_TOTAL[level][kind]);
        let scale = f64::from(ITEM_ARMOR_QUALITY[level][quality]);
        let slot = f64::from(ARMOR_LOCATION[(location - 1) as usize][kind]);
        Some((base * scale * slot + 0.5).floor() as u32)
    }
}

/// Name order matches retail_search.market_stats. Output order is the native
/// STAT_STRENGTH..STAT_MAX layout of appliedStatsV1, including unused zeroes.
#[derive(Clone, Copy, Debug)]
pub struct BareItem {
    pub armor: ArmorInput,
    pub socket: u32,
    pub primary: ItemAttributes,
    pub stamina: u32,
    /// Crit, haste, mastery, versatility, leech, speed, avoidance.
    pub ratings: [u32; 7],
    pub bonus_armor: u32,
    /// Spell power, attack power, dodge and parry.
    pub legacy: [u32; 4],
}

impl BareItem {
    pub fn applied(self, actor: NativeConversion) -> Option<[u32; 46]> {
        let mut out = [0u32; 46];
        let (stat, value) = socket_bonus(self.socket)?;
        let mut primary = self.primary;
        let [strength, agility, intellect] = &mut primary.fixed;
        let target = match stat {
            0 => strength,
            1 => agility,
            3 => intellect,
            _ => &mut out[stat],
        };
        *target = target.checked_add(value)?;
        [out[0], out[1], out[3]] = actor.project(primary)?;
        out[2] = out[2].checked_add(self.stamina)?;
        for (dst, raw) in out[27..34].iter_mut().zip(self.ratings) {
            *dst = dst.checked_add(raw)?;
        }
        out[36] = self.armor.armor()?;
        out[37] = self.bonus_armor;
        for (index, raw) in [21, 22, 39, 40].into_iter().zip(self.legacy) {
            out[index] = out[index].checked_add(raw)?;
        }
        Some(out)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn armor_slot_quality_and_shields() {
        let base = ArmorInput {
            level: 1,
            quality: 2,
            class: 4,
            subclass: 4,
            inventory: 1,
        };
        assert_eq!(base.armor(), Some(6));
        let robe = ArmorInput {
            inventory: 20,
            ..base
        };
        assert_eq!(robe.armor(), Some(8));
        assert_eq!(
            robe.armor(),
            ArmorInput {
                inventory: 5,
                ..base
            }
            .armor()
        );
        assert_eq!(
            ArmorInput {
                subclass: 6,
                inventory: 14,
                ..base
            }
            .armor(),
            Some(23)
        );
        assert_eq!(
            ArmorInput {
                inventory: 11,
                ..base
            }
            .armor(),
            Some(0)
        );
        assert_eq!(ArmorInput { level: 0, ..base }.armor(), None);
        assert_eq!(
            ArmorInput {
                level: 1301,
                ..base
            }
            .armor(),
            None
        );
    }
    #[test]
    fn socket_stat_is_added_once_and_overflow_fails_closed() {
        let mut item = BareItem {
            armor: ArmorInput {
                level: 90,
                quality: 3,
                class: 4,
                subclass: 0,
                inventory: 11,
            },
            socket: 4138,
            primary: ItemAttributes {
                fixed: [0; 3],
                hybrid: [0, 0, 0, 5],
            },
            stamina: 8,
            ratings: [1, 2, 3, 4, 5, 6, 7],
            bonus_armor: 0,
            legacy: [3, 0, 4, 0],
        };
        let actor = NativeConversion::for_spec(72).unwrap();
        let stats = item.applied(actor).unwrap();
        assert_eq!(&stats[..4], &[5, 0, 8, 0]);
        assert_eq!(&stats[27..34], &[1, 2, 5, 4, 5, 6, 7]);
        item.ratings[2] = u32::MAX;
        assert!(item.applied(actor).is_none());
        item.socket = 3198;
        assert_eq!(item.applied(actor).unwrap()[21], 4);
        item.socket = u32::MAX;
        assert!(item.applied(actor).is_none());
    }
}
