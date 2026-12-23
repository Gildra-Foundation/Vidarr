//! Conditional terms from sc_warrior.cpp at 18428cd. Each method models one
//! contribution for an eligible event, without a timer or action priority list.
use crate::{select, spell, Error, Selected};

pub struct Fury(Vec<Selected>);

#[derive(Clone, Copy)]
pub enum Strike {
    Bloodthirst,
    Bloodbath,
    RagingBlow,
    CrushingBlow,
}

impl Fury {
    pub fn new(entries: &[(u32, u8)]) -> Result<Self, Error> {
        select(72, entries).map(Self)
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
            raw(id, 3) / 100.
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
