//! Sentinel's Mark must be present at release and still active at impact.
//! Four delayed background attacks in Live 18428cd, each with its own buffs.
use super::*;

pub(super) const DAMAGE: u32 = 1253733;
// A private key below the first supported spell ID fits the event header.
pub(super) const KEY: u32 = 3;
const GAP: Ms = 150; // hunter_t::trigger_lunar_storm

pub(super) struct Storm {
    pub tick: Shot,
    count: u32,
}

impl Storm {
    pub fn new(amount: f64) -> Result<Self, Error> {
        let count = spell(1253732)
            .ok_or(Error::Unavailable)?
            .effects()
            .find(|e| e.effect.index == 1)
            .ok_or(Error::Unavailable)?
            .raw();
        // One train must finish before the next possible release (750 ms GCD).
        if count.fract() != 0. || !(1.0..5.0).contains(&count) {
            return Err(Error::Unavailable);
        }
        Ok(Self {
            tick: Shot {
                spell: KEY,
                amount,
                rolls_mark: false,
                buffed: false,
                travel: 0,
                gcd: 0,
            },
            count: count as u32,
        })
    }

    pub fn start(&self, now: Ms) -> Result<PulseTrain, Error> {
        PulseTrain::new(
            now.checked_add(GAP).ok_or(Error::Duration)?,
            GAP,
            self.count,
        )
    }
}
