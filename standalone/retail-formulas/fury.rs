//! Conditional terms from sc_warrior.cpp at 18428cd. Each method models one
//! contribution for an eligible event, without a timer or action priority list.
use crate::{select, spell, Error, Selected};

pub struct Fury(Vec<Selected>, u8);

#[derive(Clone, Copy)]
pub enum Strike {
    Bloodthirst,
    Bloodbath,
    RagingBlow,
    CrushingBlow,
}

impl Fury {
    /// Existing level-90 profiles keep their original rating and base stat tables.
    pub fn new(entries: &[(u32, u8)]) -> Result<Self, Error> {
        Self::at_level(entries, 90)
    }

    /// Level is a property of the build. Validate the race when it is supplied.
    pub fn at_level(entries: &[(u32, u8)], level: u8) -> Result<Self, Error> {
        crate::ratings::Scale::for_level(level)?;
        Ok(Self(select(72, entries)?, level))
    }

    pub fn level(&self) -> u8 {
        self.1
    }

    fn entry(&self, id: u32) -> Option<&Selected> {
        self.0.iter().find(|t| t.talent().entry == id)
    }
    fn raw(&self, id: u32, index: u16) -> f64 {
        self.entry(id).map_or(0., |t| {
            t.effects().find(|b| b.effect.index == index).unwrap().raw()
        })
    }
    /// Damage factor on Bloodthirst, Bloodbath and both hands of the two blows.
    pub fn cruelty(&self, enraged: bool) -> f64 {
        if enraged {
            1. + self.raw(112299, 1) / 100.
        } else {
            1.
        }
    }
    /// Cooldown reset roll on execute. Wrath and Fury adds percentage points.
    pub fn reset_chance(&self, strike: Strike, enraged: bool) -> Option<f64> {
        let id = match strike {
            Strike::RagingBlow => 85288,
            Strike::CrushingBlow => 335097,
            _ => return None,
        };
        if self.entry(112259).is_none() {
            return Some(0.);
        }
        let bonus = if enraged { self.raw(112255, 1) } else { 0. };
        Some((raw(id, 1) + bonus) / 100.)
    }
    /// Probability that the buff triggers on a qualifying hit. Fresh Meat forces
    /// the buff independently of the normal enrage roll, once per target.
    pub fn trigger_chance(&self, strike: Strike, first_on_target: bool) -> Option<f64> {
        let id = match strike {
            Strike::Bloodthirst => 23881,
            Strike::Bloodbath => 335096,
            _ => return None,
        };
        Some(if first_on_target && self.entry(112268).is_some() {
            1.
        } else {
            (raw(id, 3) + self.raw(112268, 1)) / 100.
        })
    }
    /// Deft Experience extends an active buff after Bloodthirst or Bloodbath.
    pub fn extension_seconds(&self, active_after_roll: bool, crit: bool) -> f64 {
        if !active_after_roll {
            return 0.;
        }
        self.raw(112292, 2) / 1000. * if crit { 2. } else { 1. }
    }
}
fn raw(id: u32, index: u16) -> f64 {
    spell(id)
        .unwrap()
        .effects()
        .find(|b| b.effect.index == index)
        .unwrap()
        .raw()
}

/// Pre-crit, pre-armor terms for a controlled weapon-only build.
/// Other talents, items, versatility and encounter debuffs are outside this model.
pub struct StrikePlan {
    damage: [[f64; 2]; 6],
}

impl StrikePlan {
    pub const IDS: [u32; 6] = [23881, 335096, 96103, 85384, 335098, 335100];

    pub fn prepare(
        main_ap: f64,
        off_ap: f64,
        mastery_points: f64,
        spite: u8,
        cruelty: u8,
    ) -> Result<Self, Error> {
        use crate::{Op, Stats, Value};
        let ranks = [(112266, spite), (112299, cruelty)];
        let entries: Vec<_> = ranks.into_iter().filter(|x| x.1 > 0).collect();
        let fury = Fury::new(&entries)?;
        let stats = Stats {
            effective_ap: main_ap,
            mastery_points,
            ..Stats::default()
        };
        let Value::Number(Op::Mastery, mastery) = spell(76856)
            .unwrap()
            .effects()
            .next()
            .unwrap()
            .evaluate(stats)?
        else {
            unreachable!()
        };
        let mut damage = [[0.; 2]; 6];
        for (row, id) in damage.iter_mut().zip(Self::IDS) {
            let hit = spell(id).unwrap();
            let off = matches!(id, 85384 | 335100);
            let power = if off { off_ap } else { main_ap };
            let Value::Number(Op::Damage, base) =
                hit.effects().next().unwrap().evaluate(Stats {
                    effective_ap: power,
                    ..stats
                })?
            else {
                unreachable!()
            };
            let class = spell(137050)
                .unwrap()
                .effects()
                .next()
                .unwrap()
                .amount_factor(hit, false)
                .expect("Fury direct aura");
            let bonus = fury.entry(112266).map_or(1., |t| {
                t.effects()
                    .next()
                    .unwrap()
                    .amount_factor(hit, false)
                    .expect("Spite direct aura")
            });
            row[0] = base * class * bonus * if off { 0.5 } else { 1. };
            row[1] = row[0] * fury.cruelty(true) * (1. + mastery);
            if row.iter().any(|d| !d.is_finite()) {
                return Err(Error::Overflow);
            }
        }
        Ok(Self { damage })
    }

    pub fn direct(&self, spell: u32, enraged: bool) -> Option<f64> {
        let row = Self::IDS.iter().position(|&id| id == spell)?;
        Some(self.damage[row][enraged as usize])
    }
}

pub mod equipped;
mod racial;
pub mod elkardia;
pub mod profile;
pub mod tree;
pub mod plate;
mod static_priority;
pub mod analytical;
pub mod rage;
pub mod auto_attacks;
pub mod haste;
pub mod rampage;
pub mod sustain;
pub mod priority;
pub mod whirlwind;
mod weapon_window;
mod charge;
pub mod thunder;
pub mod storm_bolt;
pub mod bladestorm;
pub mod reap;
pub mod burst;
pub mod rotation;
pub mod dominance;
pub mod execute;
pub mod sudden_death;
pub mod executioner;
pub mod cooldowns;
mod bloodbath;
mod odyn;
mod cold_steel;
mod utility;
