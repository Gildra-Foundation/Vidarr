//! Bare market items, live 18428cd. No effects or eligibility inference.
use crate::{
    market_stats::ArmorInput,
    market_weapon::{WeaponDamage, WeaponTables},
};
use std::collections::HashMap;
const SQUISH: i32 = 92181;

#[derive(Clone, Copy)]
struct Template {
    level: i32,
    curve: i32,
    modern: bool,
    required: i32,
    quality: i32,
    class: u32,
    subclass: u32,
    inventory: u32,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct BareBudget {
    pub scaling: ItemScaling,
    pub class: u32,
    pub subclass: u32,
    pub inventory: u32,
    pub armor: u32,
    pub weapon: Option<WeaponDamage>,
}

#[derive(Default)]
pub struct LevelTables {
    items: HashMap<i32, Template>,
    caps: HashMap<i32, i32>,
    bonuses: HashMap<i32, Vec<[i32; 5]>>,
    configs: HashMap<i32, [i32; 5]>,
    curves: HashMap<i32, Vec<(f32, f32)>>,
}
#[derive(Debug, PartialEq, Eq, Clone, Copy)]
pub enum LevelError {
    UnknownItem,
    UnknownTuning,
    UnknownBonus,
    UnknownCurve,
    MissingConfig,
    Unsupported,
    OutOfRange(i32),
}

#[derive(Clone, Copy)]
pub struct LevelInput<'a> {
    pub item: i32,
    pub player_level: i32,
    pub drop_level: i32,
    pub tuning: i32,
    pub crafted_or_redirected: bool,
    pub bonuses: &'a [i32],
}
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct ItemScaling {
    pub level: u16,
    pub required: u8,
    pub quality: u8,
}
struct State {
    required: i32,
    quality: i32,
    level: i32,
    bonus: i32,
    scaled: bool,
    player: i32,
    drop: i32,
    cap: i32,
    priority: i32,
    base_priority: i32,
    locked: bool,
}
impl LevelTables {
    pub fn parse(raw: &str) -> Option<Self> {
        let mut lines = raw.lines();
        if lines.next()? != "levels-v3 12.1.0.69587" {
            return None;
        }
        let mut db = Self::default();
        for line in lines {
            let mut fields = line.split_whitespace();
            let kind = fields.next()?;
            let id = fields.next()?.parse().ok()?;
            let mut next = || fields.next()?.parse::<i32>().ok();
            match kind {
                "i" => {
                    let template = Template {
                        level: next()?,
                        curve: next()?,
                        modern: next()? == 1,
                        required: next()?,
                        quality: next()?,
                        class: next()?.try_into().ok()?,
                        subclass: next()?.try_into().ok()?,
                        inventory: next()?.try_into().ok()?,
                    };
                    if db.items.insert(id, template).is_some() {
                        return None;
                    }
                }
                "t" => {
                    db.caps.insert(id, next()?);
                }
                "b" => db.bonuses.entry(id).or_default().push([
                    next()?,
                    next()?,
                    next()?,
                    next()?,
                    next()?,
                ]),
                "s" => {
                    db.configs
                        .insert(id, [next()?, next()?, next()?, next()?, next()?]);
                }
                "p" => {
                    let x: f32 = fields.next()?.parse().ok()?;
                    let y: f32 = fields.next()?.parse().ok()?;
                    let points = db.curves.entry(id).or_default();
                    if !x.is_finite() || !y.is_finite() || points.last().is_some_and(|p| p.0 > x) {
                        return None;
                    }
                    points.push((x, y));
                }
                _ => return None,
            }
            if fields.next().is_some() {
                return None;
            }
        }
        Some(db)
    }

    fn curve(&self, id: i32, input: i32) -> Result<i32, LevelError> {
        let points = self.curves.get(&id).ok_or(LevelError::UnknownCurve)?;
        let x = f64::from(input);
        // Keep duplicate abscissas: the exact point uses the first match,
        // interpolation to its right starts from the last.
        let i = points.partition_point(|p| f64::from(p.0) < x);
        let (end, high) = points[i.min(points.len() - 1)];
        let value = if i == 0 || i == points.len() || f64::from(end) == x {
            f64::from(high)
        } else {
            let (start, low) = points[i - 1];
            f64::from(low) + f64::from(high - low) * (x - f64::from(start)) / f64::from(end - start)
        };
        Ok(value.round() as i32)
    }

    fn apply(
        &self,
        id: i32,
        s: &mut State,
        depth: u8,
        visit: &mut impl FnMut(i32, i32, i32) -> Result<(), LevelError>,
    ) -> Result<(), LevelError> {
        if depth >= 16 {
            return Err(LevelError::Unsupported);
        }
        for &[t, a, b, c, d] in self.bonuses.get(&id).ok_or(LevelError::UnknownBonus)? {
            visit(t, a, b)?;
            match t {
                3 => s.quality = a,
                8 => s.required += a,
                50 => self.apply(a, s, depth + 1, visit)?,
                49 | 51 => {
                    let &[curve, offset, base, era, required] =
                        self.configs.get(&a).ok_or(LevelError::MissingConfig)?;
                    if t == 49 {
                        let mut req = required;
                        if s.drop > 0 && s.drop <= 80 && (req == 0 || req > s.drop) {
                            req = s.drop;
                        }
                        if s.cap > 0 && (req == 0 || req > s.cap) {
                            req = s.cap;
                        }
                        if req > 0 {
                            s.required = req;
                        }
                    }
                    let level = if t == 51 && s.drop > 0 {
                        if s.cap > 0 {
                            s.drop.min(s.cap)
                        } else {
                            s.drop
                        }
                    } else {
                        base
                    };
                    let target = if t == 49 && era < 2 { SQUISH } else { curve };
                    s.level = self.curve(target, level)? + offset;
                    // Configuration 296 returns a pre-Midnight item budget.
                    // An absent drop level cannot be inferred from the template.
                    if t == 51 && era == 1 {
                        if s.drop <= 0 {
                            return Err(LevelError::Unsupported);
                        }
                        s.level = self.curve(SQUISH, s.level)?;
                    }
                    s.scaled = true;
                }
                48 => {
                    s.level = self.curve(a, b)?;
                    if c == 1 {
                        s.level = self.curve(SQUISH, s.level)?;
                    }
                    s.scaled = true;
                }
                1 if !s.locked && !s.scaled => {
                    s.bonus += a;
                    s.level += a;
                }
                42 if !s.locked && !s.scaled && b < s.base_priority => {
                    s.level = a + s.bonus;
                    s.base_priority = b;
                }
                52 | 53 if t == 52 || s.scaled => {
                    s.bonus += a;
                    s.level += a;
                }
                11 | 13 if b < s.priority && (t == 11 || s.drop > 0) => {
                    if d != 0 {
                        s.level = self.curve(d, if t == 11 { s.player } else { s.drop })? + s.bonus;
                    }
                    s.priority = b;
                }
                // Remaining entries in this revision do not alter bare PvE item level.
                0..=53 => (),
                _ => return Err(LevelError::Unsupported),
            }
        }
        Ok(())
    }

    pub fn level(&self, input: LevelInput<'_>) -> Result<u16, LevelError> {
        self.scale(input).map(|s| s.level)
    }
    pub fn scale(&self, input: LevelInput<'_>) -> Result<ItemScaling, LevelError> {
        let template = *self.items.get(&input.item).ok_or(LevelError::UnknownItem)?;
        self.scale_template(input, template, &mut |_, _, _| Ok(()))
    }

    /// The caller still needs to check usability, stats, effects, and enhancements.
    pub fn budget(
        &self,
        weapons: &WeaponTables,
        input: LevelInput<'_>,
    ) -> Result<BareBudget, LevelError> {
        self.budget_with(weapons, input, |_, _, _| Ok(()))
    }

    /// Stat allocations follow the exact same recursive, ordered traversal.
    pub(crate) fn budget_with(
        &self,
        weapons: &WeaponTables,
        input: LevelInput<'_>,
        mut visit: impl FnMut(i32, i32, i32) -> Result<(), LevelError>,
    ) -> Result<BareBudget, LevelError> {
        let template = *self.items.get(&input.item).ok_or(LevelError::UnknownItem)?;
        let Template {
            class,
            subclass,
            inventory,
            ..
        } = template;
        let scaling = self.scale_template(input, template, &mut visit)?;
        let armor = ArmorInput {
            level: scaling.level.into(),
            quality: scaling.quality.into(),
            class,
            subclass,
            inventory,
        }
        .armor()
        .ok_or(LevelError::Unsupported)?;
        let weapon = match class {
            2 => Some(
                weapons
                    .damage(input.item, scaling)
                    .ok_or(LevelError::Unsupported)?,
            ),
            4 => None,
            _ => return Err(LevelError::Unsupported),
        };
        Ok(BareBudget {
            scaling,
            class,
            subclass,
            inventory,
            armor,
            weapon,
        })
    }

    fn scale_template(
        &self,
        input: LevelInput<'_>,
        template: Template,
        visit: &mut impl FnMut(i32, i32, i32) -> Result<(), LevelError>,
    ) -> Result<ItemScaling, LevelError> {
        let Template {
            level,
            curve,
            modern,
            required,
            quality,
            ..
        } = template;
        let cap = if input.tuning == 0 {
            0
        } else {
            *self
                .caps
                .get(&input.tuning)
                .ok_or(LevelError::UnknownTuning)?
        };
        if !(1..=90).contains(&input.player_level)
            || !(0..=90).contains(&input.drop_level)
            || input.bonuses.len() > 64
        {
            return Err(LevelError::Unsupported);
        }
        let mut s = State {
            required,
            quality,
            level,
            cap,
            player: input.player_level,
            drop: input.drop_level,
            scaled: false,
            bonus: 0,
            priority: i32::MAX,
            base_priority: i32::MAX,
            locked: input.bonuses.iter().any(|id| matches!(id, 7215 | 7250)),
        };
        let mut order = [(false, 0); 64];
        let sorted = &mut order[..input.bonuses.len()];
        let mut player_scaling = false;
        for (pair, &id) in sorted.iter_mut().zip(input.bonuses) {
            let ops = self.bonuses.get(&id).ok_or(LevelError::UnknownBonus)?;
            player_scaling |= ops.iter().any(|op| op[0] == 11);
            *pair = (ops.iter().any(|op| matches!(op[0], 52 | 53)), id);
        }
        sorted.sort_unstable();
        for &(_, id) in sorted.iter() {
            self.apply(id, &mut s, 0, visit)?;
        }
        let bare = modern
            && sorted.is_empty()
            && input.drop_level == 0
            && input.tuning == 0
            && !input.crafted_or_redirected;
        if !s.scaled && !bare {
            s.level = self.curve(SQUISH, s.level)?;
        }
        if curve != 0 && !player_scaling {
            s.level = self.curve(curve, input.player_level)? + s.bonus;
        }
        if !(1..=1000).contains(&s.level) {
            return Err(LevelError::OutOfRange(s.level));
        }
        if !(0..=90).contains(&s.required) || !(0..=7).contains(&s.quality) {
            return Err(LevelError::Unsupported);
        }
        Ok(ItemScaling {
            level: s.level as u16,
            required: s.required as u8,
            quality: s.quality as u8,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    const RAW: &str = "levels-v3 12.1.0.69587
i 33428 30 0 0 20 2 4 1 5
t 1695 1
t 2872 0
b 6657 50 6656 0 0 0
b 6656 51 144 0 0 0
b 20 52 2 0 0 0
b 21 50 21 0 0 0
s 144 16520 -6 0 0 0
p 16520 0 1
p 16520 11 6
p 16520 16 11
p 16520 16 12
p 16520 21 17";
    #[test]
    fn player_curves_are_separate_from_drop_curves_and_requirements() {
        let db = LevelTables::parse(&format!(
            "{RAW}
i 501 20 701 0 90 2 4 1 5
b 502 11 0 1 0 702
b 503 13 0 1 0 702
p 701 81 110
p 701 90 200
p 702 81 120
p 702 90 210
p 92181 0 0
p 92181 210 210"
        ))
        .unwrap();
        let base = LevelInput {
            item: 501,
            player_level: 81,
            drop_level: 90,
            tuning: 0,
            bonuses: &[],
            crafted_or_redirected: false,
        };
        assert_eq!(db.level(base), Ok(110));
        assert_eq!(db.scale(base).unwrap().required, 90);
        assert_eq!(
            db.level(LevelInput {
                player_level: 90,
                ..base
            }),
            Ok(200)
        );
        assert_eq!(
            db.level(LevelInput {
                bonuses: &[502],
                ..base
            }),
            Ok(120)
        );
        let drop = LevelInput {
            item: 33428,
            bonuses: &[503],
            ..base
        };
        assert_eq!(db.level(drop), Ok(210));
        assert_eq!(
            db.level(LevelInput {
                drop_level: 0,
                ..drop
            }),
            Ok(30)
        );
        for player_level in [0, 91] {
            assert_eq!(
                db.level(LevelInput {
                    player_level,
                    ..base
                }),
                Err(LevelError::Unsupported)
            );
        }
    }

    #[test]
    fn scale_signed_before_converting_to_level() {
        let db = LevelTables::parse(RAW).unwrap();
        let input = LevelInput {
            item: 33428,
            player_level: 90,
            drop_level: 20,
            tuning: 1695,
            bonuses: &[6657],
            crafted_or_redirected: false,
        };
        assert_eq!(db.level(input), Err(LevelError::OutOfRange(-5)));
        let uncapped = LevelInput {
            tuning: 2872,
            ..input
        };
        assert_eq!(
            db.level(LevelInput {
                drop_level: 11,
                ..uncapped
            }),
            Err(LevelError::OutOfRange(0))
        );
        assert_eq!(
            db.level(LevelInput {
                tuning: 6919,
                ..input
            }),
            Err(LevelError::UnknownTuning)
        );
        assert_eq!(
            db.level(LevelInput {
                bonuses: &[21],
                ..uncapped
            }),
            Err(LevelError::Unsupported)
        );
        assert_eq!(
            db.level(LevelInput {
                bonuses: &[999],
                ..uncapped
            }),
            Err(LevelError::UnknownBonus)
        );
        assert_eq!(
            db.level(LevelInput {
                bonuses: &[20, 6657],
                ..uncapped
            }),
            Ok(12)
        );
        assert_eq!(
            db.level(LevelInput {
                bonuses: &[6657, 20],
                ..uncapped
            }),
            Ok(12)
        );
    }
    #[test]
    fn config_49_caps_required_level_and_preserves_fixed_item_budget() {
        let db = LevelTables::parse(&format!(
            "{RAW}\nb 900 49 1 0 0 0\nb 900 3 4 0 0 0\ns 1 16520 3 11 2 90"
        ))
        .unwrap();
        let base = LevelInput {
            item: 33428,
            player_level: 90,
            drop_level: 80,
            tuning: 2872,
            bonuses: &[900],
            crafted_or_redirected: false,
        };
        assert_eq!(
            db.scale(base),
            Ok(ItemScaling {
                level: 9,
                required: 80,
                quality: 4
            })
        );
        assert_eq!(
            db.scale(LevelInput {
                drop_level: 81,
                ..base
            })
            .unwrap()
            .required,
            90
        );
        assert_eq!(
            db.scale(LevelInput {
                tuning: 1695,
                ..base
            })
            .unwrap()
            .required,
            1
        );
        assert_eq!(
            db.scale(LevelInput {
                bonuses: &[6657],
                ..base
            })
            .unwrap()
            .required,
            20
        );
    }

    #[test]
    fn only_legacy_drop_configs_squish_the_result_after_the_offset() {
        let db = LevelTables::parse(&format!(
            "{RAW}
b 10382 51 296 0 0 0
s 296 71408 0 0 1 0
p 71408 70 408
p 71408 77 532
p 71408 78 538
p 71408 79 545
p 92181 342 70
p 92181 571 80
t 800 70
b 901 51 297 0 0 0
s 297 71408 0 0 2 0
b 902 51 298 0 0 0
s 298 71408 -130 0 1 0"
        ))
        .unwrap();
        let base = LevelInput {
            item: 33428,
            player_level: 90,
            drop_level: 78,
            tuning: 2872,
            bonuses: &[10382],
            crafted_or_redirected: false,
        };
        for (drop_level, expected) in [(70, 73), (77, 78), (78, 79), (79, 79)] {
            let item = db.scale(LevelInput { drop_level, ..base }).unwrap();
            assert_eq!((item.level, item.required), (expected, 20));
        }
        assert_eq!(
            db.level(LevelInput {
                tuning: 800,
                ..base
            }),
            Ok(73)
        );
        assert_eq!(
            db.level(LevelInput {
                drop_level: 0,
                ..base
            }),
            Err(LevelError::Unsupported)
        );
        assert_eq!(
            db.level(LevelInput {
                bonuses: &[901],
                ..base
            }),
            Ok(538)
        );
        assert_eq!(
            db.level(LevelInput {
                bonuses: &[902],
                ..base
            }),
            Ok(73)
        );
    }

    #[test]
    fn interpolation_matches_dbc_at_duplicate_breakpoints() {
        let db = LevelTables::parse(RAW).unwrap();
        for (x, y) in [(-1, 1), (16, 11), (17, 13), (22, 17)] {
            assert_eq!(db.curve(16520, x), Ok(y));
        }
    }
}
