//! Static item budgets, rating formulas and analytical proc coverage.
use crate::Ms;
pub mod hunt;
pub mod keeper;

pub struct Rule {
    pub id: u32,
    pub level: u32,
    pub driver: u32,
    pub rate: f64,
    pub value: f64,
    pub duration: Ms,
}

pub struct UlatekRule {
    pub level: u32,
    pub primary: f64,
    pub damage: f64,
    pub gain: f64,
    pub cap: usize,
    pub duration: Ms,
    pub cooldown: Ms,
    pub rate: f64,
    pub velocity: f64,
}
impl UlatekRule {
    pub fn strength(&self, n: usize) -> f64 {
        self.primary.floor() + (self.gain * n as f64).floor()
    }
}
