//! Static paired item parameters per independently verified item level.
use crate::Ms;
pub struct Rule {
    pub level: u32,
    pub venom_rate: f64,
    pub guillotine_rate: f64,
    pub chain: usize,
    pub chain_factor: f64,
    pub burst_radius: usize,
    pub tick: f64,
    pub burst: f64,
    pub hit: f64,
    pub missing: f64,
    pub bonus: f64,
    pub travel: Ms,
    pub period: Ms,
    pub duration: Ms,
    pub cap: usize,
}

#[derive(Clone, Copy)]
pub struct Damage {
    pub tick: f64,
    pub burst: f64,
    pub hit: f64,
}

impl Damage {
    pub fn level(level: u32) -> Result<Self, crate::Error> {
        crate::ZULJAN_LEVELS
            .iter()
            .find(|r| r.0 == level)
            .map(|r| r.1)
            .ok_or(crate::Error::Entry)
    }
}
