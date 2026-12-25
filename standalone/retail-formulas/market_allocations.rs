//! Bare market attributes for the pinned Live tables. Socketed gems, enchants,
//! set bonuses and proc effects belong to the subsequent loadout stage.
use crate::{
    hybrid::ItemAttributes,
    market_level::{BareBudget, LevelError, LevelInput, LevelTables},
    market_stats::{ArmorInput, BareItem},
    market_weapon::WeaponTables,
};
use std::collections::HashMap;

#[derive(Clone, Copy, Default)]
struct Allocation {
    code: i32,
    points: i32,
    cost: f32,
}
#[derive(Clone, Copy)]
struct Template {
    start: usize,
    len: usize,
    socket: u32,
}
struct Curve {
    points: [f32; 15],
    rating: [f64; 4],
    stamina: [f64; 4],
    cost: f64,
}

#[derive(Default)]
pub struct AllocationTables {
    items: HashMap<i32, Template>,
    entries: Vec<Allocation>,
    curves: Vec<Curve>,
}

#[derive(Clone, Copy, Default)]
pub struct StatModifiers {
    /// Modifier 29 followed by 30. Zero means absent.
    pub crafted: [i32; 2],
    /// Modifier 64 changes the stat source, not the host level or socket cost.
    pub redirect: i32,
}

fn index(code: i32) -> Option<usize> {
    Some(match code {
        4 => 0,
        3 => 1,
        5 => 2,
        73 => 3,
        72 => 4,
        74 => 5,
        71 => 6,
        7 => 7,
        32 => 8,
        36 => 9,
        49 => 10,
        40 => 11,
        62 => 12,
        61 => 13,
        63 => 14,
        50 => 15,
        45 => 16,
        38 | 39 => 17,
        13 => 18,
        14 => 19,
        _ => return None,
    })
}

#[derive(Default)]
struct Slots {
    rows: [Allocation; 10],
    len: usize,
}
impl Slots {
    fn apply(&mut self, kind: i32, code: i32, points: i32) -> Result<(), LevelError> {
        if index(code).is_none() {
            return Ok(());
        }
        let slots = &mut self.rows[..self.len];
        match kind {
            2 => {
                if let Some(slot) = slots.iter_mut().find(|r| r.code == code) {
                    slot.points = slot
                        .points
                        .checked_add(points)
                        .ok_or(LevelError::Unsupported)?;
                } else {
                    let row = self.rows.get_mut(self.len).ok_or(LevelError::Unsupported)?;
                    row.code = code;
                    row.points = points;
                    self.len += 1;
                }
            }
            25 => {
                if let Some(first) = slots.iter().find(|r| matches!(r.code, 24 | 25)) {
                    let old = first.code;
                    for row in slots.iter_mut().filter(|r| r.code == old) {
                        row.code = code;
                    }
                }
            }
            _ => (),
        }
        Ok(())
    }

    fn craft(&mut self, crafted: [i32; 2]) -> Result<(), LevelError> {
        for (placeholder, new) in (24..=25).zip(crafted.into_iter().filter(|&n| n != 0)) {
            if !matches!(new, 32 | 36 | 40 | 49) {
                return Err(LevelError::Unsupported);
            }
            for a in &mut self.rows[..self.len] {
                if a.code == placeholder {
                    a.code = new;
                }
            }
        }
        Ok(())
    }
}

impl Curve {
    fn totals(&self, b: BareBudget, slots: Slots) -> Option<[u32; 20]> {
        let bucket = match b.class {
            2 => match b.subclass {
                1 | 2 | 3 | 5 | 6 | 8 | 10 | 16 | 18 => 0,
                _ => 3,
            },
            4 => match b.inventory {
                1 | 5 | 7 | 20 => 0,
                3 | 6 | 8 | 10 | 12 => 1,
                2 | 9 | 11 | 16 => 2,
                14 | 22 | 23 => 3,
                _ => return None,
            },
            _ => return None,
        };
        let quality = match b.scaling.quality {
            0 => return Some([0; 20]),
            4 | 5 => 0,
            3 | 7 => 1,
            _ => 2,
        };
        let budget = f64::from(self.points[quality * 5 + bucket]);
        let mult = match b.inventory {
            2 | 11 => 3,
            12 => 2,
            13 | 15 | 17 | 21 | 22 | 25 | 26 => 1,
            _ => 0,
        };
        let mut totals = [0u32; 20];
        if budget == 0. {
            return Some(totals);
        }
        for (pos, a) in slots.rows[..slots.len].iter().enumerate() {
            let Some(i) = index(a.code) else {
                if matches!(a.code, 6 | 15 | 22 | 23 | 31 | 35 | 37 | 57) {
                    return None;
                }
                continue;
            };
            if pos >= 9 {
                return None;
            }
            if a.points <= 0 {
                continue;
            }
            let coefficient = match a.code {
                7 => self.stamina[mult],
                13 | 14 | 32 | 36 | 40 | 49 | 50 | 61..=63 => self.rating[mult],
                _ => 1.,
            };
            // Only the socket penalty uses round-to-even. Equal stats may
            // appear in multiple slots and must be rounded independently.
            let penalty = (f64::from(a.cost) * self.cost).round_ties_even();
            let raw = f64::from(a.points) * budget * 0.0001 - penalty;
            let value = (raw * if coefficient == 0. { 1. } else { coefficient }).round();
            if !(0.0..=u32::MAX as f64).contains(&value) {
                return None;
            }
            totals[i] = totals[i].checked_add(value as u32)?;
        }
        Some(totals)
    }
}

impl AllocationTables {
    pub fn parse(raw: &str) -> Option<Self> {
        let mut lines = raw.lines();
        if lines.next()? != "allocations-v1 12.1.0.69587" {
            return None;
        }
        let mut db = Self::default();
        for line in lines {
            let mut f = line.split_whitespace();
            match f.next()? {
                "a" => db.entries.push(Allocation {
                    code: f.next()?.parse().ok()?,
                    points: f.next()?.parse().ok()?,
                    cost: f.next()?.parse().ok()?,
                }),
                "i" => {
                    let id = f.next()?.parse().ok()?;
                    let t = Template {
                        start: f.next()?.parse().ok()?,
                        len: f.next()?.parse().ok()?,
                        socket: f.next()?.parse().ok()?,
                    };
                    if t.len > 10
                        || t.start.checked_add(t.len)? > db.entries.len()
                        || db.items.insert(id, t).is_some()
                    {
                        return None;
                    }
                }
                "p" => {
                    let mut row = Curve {
                        points: [0.; 15],
                        rating: [0.; 4],
                        stamina: [0.; 4],
                        cost: 0.,
                    };
                    for n in &mut row.points {
                        *n = f.next()?.parse().ok()?;
                    }
                    for n in row.rating.iter_mut().chain(&mut row.stamina) {
                        *n = f.next()?.parse().ok()?;
                    }
                    row.cost = f.next()?.parse().ok()?;
                    db.curves.push(row);
                }
                _ => return None,
            }
            if f.next().is_some() {
                return None;
            }
        }
        if db.curves.len() != 1300 || db.items.is_empty() {
            return None;
        }
        Some(db)
    }

    pub fn resolve(
        &self,
        levels: &LevelTables,
        weapons: &WeaponTables,
        input: LevelInput<'_>,
        mods: StatModifiers,
    ) -> Result<(BareBudget, BareItem), LevelError> {
        self.resolve_with(levels, weapons, input, mods, |_, _, _| Ok(()))
    }

    pub(crate) fn resolve_with(
        &self,
        levels: &LevelTables,
        weapons: &WeaponTables,
        mut input: LevelInput<'_>,
        mods: StatModifiers,
        mut visit: impl FnMut(i32, i32, i32) -> Result<(), LevelError>,
    ) -> Result<(BareBudget, BareItem), LevelError> {
        let host = self.items.get(&input.item).ok_or(LevelError::UnknownItem)?;
        let src = if mods.redirect != 0 {
            self.items
                .get(&mods.redirect)
                .ok_or(LevelError::UnknownItem)?
        } else {
            host
        };
        let mut slots = Slots {
            len: src.len,
            ..Slots::default()
        };
        slots.rows[..src.len].copy_from_slice(&self.entries[src.start..src.start + src.len]);
        for (i, row) in slots.rows.iter_mut().enumerate() {
            row.cost = if i < host.len {
                self.entries[host.start + i].cost
            } else {
                0.
            };
        }
        input.crafted_or_redirected = mods.crafted != [0, 0] || mods.redirect != 0;
        let b = levels.budget_with(weapons, input, |kind, a, v| {
            visit(kind, a, v)?;
            slots.apply(kind, a, v)
        })?;
        slots.craft(mods.crafted)?;
        let raw = self.curves[usize::from(b.scaling.level) - 1]
            .totals(b, slots)
            .ok_or(LevelError::Unsupported)?;
        Ok((
            b,
            BareItem {
                armor: ArmorInput {
                    level: b.scaling.level.into(),
                    quality: b.scaling.quality.into(),
                    class: b.class,
                    subclass: b.subclass,
                    inventory: b.inventory,
                },
                socket: host.socket,
                primary: ItemAttributes {
                    fixed: raw[..3].try_into().unwrap(),
                    hybrid: raw[3..7].try_into().unwrap(),
                },
                stamina: raw[7],
                ratings: raw[8..15].try_into().unwrap(),
                bonus_armor: raw[15],
                legacy: raw[16..].try_into().unwrap(),
            },
        ))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::market_level::ItemScaling;
    fn budget() -> BareBudget {
        BareBudget {
            scaling: ItemScaling {
                level: 90,
                required: 80,
                quality: 4,
            },
            class: 4,
            subclass: 1,
            inventory: 1,
            weapon: None,
            armor: 0,
        }
    }
    fn curve() -> Curve {
        Curve {
            points: [10.; 15],
            rating: [1., 2., 3., 4.],
            stamina: [2.; 4],
            cost: 5.,
        }
    }
    #[test]
    fn allocation_adds_before_rounding_but_crafted_placeholders_round_separately() {
        let mut slots = Slots::default();
        for _ in 0..2 {
            slots.apply(2, 32, 500).unwrap();
        }
        assert_eq!(curve().totals(budget(), slots).unwrap()[8], 1);
        let mut crafted = Slots {
            len: 2,
            ..Slots::default()
        };
        crafted.rows[..2].fill(Allocation {
            code: 24,
            points: 500,
            cost: 0.,
        });
        crafted.craft([32, 0]).unwrap();
        assert_eq!(curve().totals(budget(), crafted).unwrap()[8], 2);
    }
    #[test]
    fn missive_consumes_first_placeholder_group_before_crafted_modifiers() {
        let mut slots = Slots {
            len: 3,
            ..Slots::default()
        };
        for (row, code) in slots.rows.iter_mut().zip([25, 24, 25]) {
            row.code = code;
            row.points = 1000;
        }
        slots.apply(25, 36, 0).unwrap();
        slots.craft([40, 49]).unwrap();
        let stats = curve()
            .totals(
                BareBudget {
                    inventory: 11,
                    ..budget()
                },
                slots,
            )
            .unwrap();
        assert_eq!(&stats[8..12], &[0, 8, 0, 4]);
    }
    #[test]
    fn socket_penalty_rounds_to_even_before_stamina_multiplier() {
        let mut slots = Slots {
            len: 1,
            ..Slots::default()
        };
        slots.rows[0] = Allocation {
            code: 7,
            points: 10000,
            cost: 0.5,
        };
        assert_eq!(curve().totals(budget(), slots).unwrap()[7], 16);
    }
}
