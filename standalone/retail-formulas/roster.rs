//! Offline preparation only. A matching spell name, gear snapshot or talent
//! tree never authorizes a combat policy for an arbitrary encounter.
use crate::{stock, Error, ROSTER, STOCK};
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Role {
    Damage,
    Tank,
    Healer,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Primary {
    Strength,
    Agility,
    Intellect,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Resource {
    Rage,
    Mana,
    HolyPower,
    Focus,
    Energy,
    ComboPoints,
    Insanity,
    Runes,
    RunicPower,
    Maelstrom,
    ArcaneCharges,
    SoulShards,
    Chi,
    AstralPower,
    Fury,
    Essence,
}

pub struct Action {
    pub name: &'static str,
    /// Name matches, including alternatives. Never auto-select an ID.
    pub candidates: &'static [u32],
}
pub struct Blueprint {
    pub id: u16,
    pub role: Role,
    pub primary: Primary,
    pub resources: &'static [Resource],
    pub anchors: [u32; 2],
    pub mechanic: &'static str,
    pub talents: &'static [u32],
    pub priority_rows: usize,
    pub actions: &'static [Action],
}

pub fn get(id: u16) -> Result<&'static Blueprint, Error> {
    ROSTER
        .binary_search_by_key(&id, |x| x.id)
        .map(|i| &ROSTER[i])
        .map_err(|_| Error::Spec)
}

impl Blueprint {
    pub fn profiles(&self) -> impl Iterator<Item = &'static stock::Profile> + '_ {
        STOCK.iter().filter(|p| p.spec == self.id)
    }
    pub fn gear(&self, name: &str) -> Result<stock::Gear, Error> {
        let p = stock::profile(name)
            .filter(|p| p.spec == self.id)
            .ok_or(Error::Spec)?;
        p.gear()
    }
    pub fn action(&self, name: &str) -> Option<&Action> {
        self.actions
            .binary_search_by_key(&name, |a| a.name)
            .ok()
            .map(|i| &self.actions[i])
    }
}
