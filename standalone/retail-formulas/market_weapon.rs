//! Bare weapon template + per-level quality budgets from SimC 18428cd.
//! Keep raw combat DPS separate from the rounded damage shown to players.
#[derive(Clone, Copy, Debug)]
pub struct WeaponTemplate {
    pub inventory: u32,
    pub subclass: u32,
    pub flags_2: u32,
    pub delay_ms: u32,
    pub spread: f32,
}
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct WeaponDamage {
    pub min: u32,
    pub max: u32,
    pub speed: f64,
    pub combat_dps: f64,
    pub tooltip_dps: f64,
}
impl WeaponTemplate {
    /// Budgets in DBC order: 1H, caster 1H, 2H, caster 2H.
    pub fn damage(self, budgets: [f32; 4]) -> Option<WeaponDamage> {
        let caster = usize::from(self.flags_2 & 0x200 != 0);
        let index = match self.inventory {
            13 | 21 | 22 => caster,
            17 => 2 + caster,
            15 | 25 | 26 => match self.subclass {
                2 | 3 | 18 => 2,
                16 => 0,
                19 => 1,
                _ => return None,
            },
            _ => return None,
        };
        let combat_dps = f64::from(budgets[index]);
        if self.delay_ms == 0
            || !combat_dps.is_finite()
            || combat_dps <= 0.
            || !(0.0..=2.0).contains(&self.spread)
        {
            return None;
        }
        let speed = f64::from(self.delay_ms) / 1000.;
        let damage = combat_dps * f64::from(self.delay_ms) / 1000.;
        // The range expressions are evaluated in float before promotion.
        let min = (damage * f64::from(1. - self.spread / 2.)).floor();
        let max = (damage * f64::from(1. + self.spread / 2.) + 0.5).floor();
        if max > f64::from(u32::MAX) {
            return None;
        }
        Some(WeaponDamage {
            min: min as u32,
            max: max as u32,
            speed,
            combat_dps,
            tooltip_dps: (min + max) / 2. / speed,
        })
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn level_one_caster_dagger_cannot_supply_a_positive_damage_tooltip() {
        // M50, uncommon dagger. Both endpoints round to zero even with
        // a positive unrounded DBC budget. Preserve both measurements.
        let dagger = WeaponTemplate {
            inventory: 13,
            subclass: 15,
            flags_2: 512,
            delay_ms: 1800,
            spread: 0.5,
        };
        let rounded = dagger.damage([0.40364, 0.20182, 0., 0.]).unwrap();
        assert_eq!((rounded.min, rounded.max, rounded.tooltip_dps), (0, 0, 0.));
        assert_eq!(rounded.combat_dps, f64::from(0.20182_f32));
        assert_eq!(dagger.damage([0.; 4]), None);
        let physical = WeaponTemplate {
            flags_2: 0,
            ..dagger
        };
        let damage = physical.damage([0.40364, 0.20182, 0., 0.]).unwrap();
        assert_eq!((damage.min, damage.max), (0, 1));
    }

    #[test]
    fn budgets_follow_weapon_family_and_caster_flag() {
        let template = WeaponTemplate {
            inventory: 13,
            subclass: 7,
            flags_2: 0,
            delay_ms: 2600,
            spread: 0.5,
        };
        let damage = |inventory, subclass, flags_2| {
            WeaponTemplate {
                inventory,
                subclass,
                flags_2,
                ..template
            }
            .damage([1., 2., 3., 4.])
        };
        let base = damage(13, 7, 0).unwrap();
        assert_eq!((base.min, base.max), (1, 3));
        assert_eq!(base.tooltip_dps, 2. / 2.6);
        assert_eq!(damage(17, 10, 512).unwrap().combat_dps, 4.);
        assert_eq!(damage(26, 19, 0).unwrap().combat_dps, 2.);
        assert_eq!(damage(15, 2, 512).unwrap().combat_dps, 3.);
        assert_eq!(damage(26, 0, 0), None);
        assert_eq!(template.damage([f32::NAN; 4]), None);
    }
}

/// Immutable DBC tables. The quality index is selected only after bonus application.
pub struct WeaponTables {
    templates: std::collections::HashMap<i32, WeaponTemplate>,
    budgets: Vec<[f32; 4]>,
}

impl WeaponTables {
    pub fn parse(raw: &str) -> Option<Self> {
        let mut lines = raw.lines();
        if lines.next()? != "weapons-v1 12.1.0.69587" {
            return None;
        }
        let mut templates = std::collections::HashMap::new();
        let mut budgets = Vec::new();
        for line in lines {
            let mut fields = line.split_whitespace();
            match fields.next()? {
                "w" => {
                    let id = fields.next()?.parse().ok()?;
                    let template = WeaponTemplate {
                        inventory: fields.next()?.parse().ok()?,
                        subclass: fields.next()?.parse().ok()?,
                        flags_2: fields.next()?.parse().ok()?,
                        delay_ms: fields.next()?.parse().ok()?,
                        spread: fields.next()?.parse().ok()?,
                    };
                    if templates.insert(id, template).is_some() {
                        return None;
                    }
                }
                "d" => {
                    let mut row = [0.; 4];
                    for n in &mut row {
                        *n = fields.next()?.parse().ok()?;
                    }
                    budgets.push(row);
                }
                _ => return None,
            }
            if fields.next().is_some() {
                return None;
            }
        }
        if budgets.len() != 1300 * 7 || templates.is_empty() {
            return None;
        }
        Some(Self { templates, budgets })
    }
    pub fn damage(
        &self,
        item: i32,
        scaled: crate::market_level::ItemScaling,
    ) -> Option<WeaponDamage> {
        let index = usize::from(scaled.level.checked_sub(1)?) * 7
            + if scaled.quality > 6 {
                4
            } else {
                usize::from(scaled.quality)
            };
        self.templates.get(&item)?.damage(*self.budgets.get(index)?)
    }
}
