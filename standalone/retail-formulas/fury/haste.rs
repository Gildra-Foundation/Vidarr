//! M70 haste terms with no sampling. Attack haste is the duration ratio
//! already used by Precombat. Only the two white attacks use swing_time.
//! A snapshot has no assumed uptime. The containing law owns the clocks.
mod clock;
use super::{auto_attacks::Active, equipped::Precombat, raw, Fury};
use crate::{spell, Error, Lifetime, Ms};
pub use clock::{Timers, Trigger};

#[derive(Clone, Copy, Default, PartialEq, Eq, Debug)]
pub struct Buffs {
    pub frenzy: u8,
    pub violent_euphoria: bool,
    pub surge_of_adrenaline: bool,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Speed {
    /// Time multiplier for the next GCD and hasted cooldowns, before floors.
    pub attack_haste: f64,
    /// Time multiplier for both weapons before rounding their periods.
    pub swing_time: f64,
    /// Per-hit bonus from Surge, before armor.
    pub swing_damage: f64,
}

#[derive(Clone, Copy, Debug)]
pub struct Rules {
    enrage: f64,
    stance: Option<f64>,
    wild: f64,
    euphoria: f64,
    frenzy: f64,
    surge: [f64; 2],
    pub frenzy_max: u8,
    pub frenzy_ms: Ms,
    pub wild_ms: Ms,
    pub wild_icd_ms: Ms,
    pub surge_ms: Ms,
    pub euphoria_ms: Ms,
}

impl Fury {
    /// Compile once per talent selection. A zero duration means the driver
    /// is absent. Passive Wild Strikes is already in Precombat.
    pub fn haste_rules(&self) -> Result<Rules, Error> {
        let duration = |entry, id| {
            if self.entry(entry).is_none() {
                return Ok(0);
            }
            match spell(id).and_then(|s| s.timing.duration) {
                Some(Lifetime::Finite(ms)) if ms > 0 => Ok(ms),
                _ => Err(Error::Entry),
            }
        };
        let wild_ms = duration(112224, 392778)?;
        let wild_icd_ms = if let Some(t) = self.entry(112224) {
            let proc = t
                .effects()
                .find(|e| e.effect.index == 2)
                .ok_or(Error::Entry)?;
            if proc.effect.trigger != 392778 {
                return Err(Error::Entry);
            }
            spell(t.talent().spell)
                .and_then(|s| s.timing.internal_ms)
                .ok_or(Error::Entry)?
        } else {
            0
        };
        let frenzy_ms = duration(112275, 335082)?;
        let frenzy_max = if frenzy_ms > 0 {
            u8::try_from(
                spell(335082)
                    .and_then(|s| s.max_stacks)
                    .ok_or(Error::Entry)?,
            )
            .map_err(|_| Error::Overflow)?
        } else {
            0
        };
        let stance = self.entry(112182).map(|_| {
            if self.entry(134031).is_some() {
                1. + self.raw(112182, 6) / 100.
            } else {
                1.
            }
        });
        Ok(Rules {
            stance,
            enrage: if self.entry(112267).is_some() {
                1. + raw(184362, 1) / 100.
            } else {
                1.
            },
            wild: 1. + self.raw(112224, 2) / 100.,
            frenzy: self.raw(112275, 1) / 100.,
            euphoria: 1. + raw(1270731, 1) / 100.,
            surge: [1. + raw(1265560, 1) / 100., 1. + raw(1265560, 2) / 100.],
            wild_ms,
            wild_icd_ms,
            frenzy_ms,
            frenzy_max,
            surge_ms: duration(136449, 1265560)?,
            euphoria_ms: duration(136076, 1270731)?,
        })
    }
}

impl Rules {
    /// M70 parse_effects.cpp:1226–1250 and sc_warrior.cpp:9575–9627.
    /// Frenzy sums within one aura, distinct multipliers compose.
    pub fn speed(&self, stats: &Precombat, active: Active, buffs: Buffs) -> Result<Speed, Error> {
        if buffs.frenzy > self.frenzy_max
            || (buffs.violent_euphoria && self.euphoria_ms == 0)
            || (buffs.surge_of_adrenaline && self.surge_ms == 0)
            || (active.wild_strikes && self.wild_ms == 0)
        {
            return Err(Error::Entry);
        }
        let mut haste = stats.attack_haste;
        if active.enraged {
            haste /= self.enrage;
        }
        haste /= 1. + f64::from(buffs.frenzy) * self.frenzy;
        if buffs.violent_euphoria {
            haste /= self.euphoria;
        }
        let mut swing_time = haste;
        if active.berserker_stance {
            swing_time /= self.stance.ok_or(Error::Entry)?;
        }
        if active.wild_strikes {
            swing_time /= self.wild;
        }
        let mut swing_damage = 1.;
        if buffs.surge_of_adrenaline {
            swing_time /= self.surge[0];
            swing_damage = self.surge[1];
        }
        if !haste.is_finite() || haste <= 0. || !swing_time.is_finite() || swing_time <= 0. {
            return Err(Error::Stats);
        }
        Ok(Speed {
            attack_haste: haste,
            swing_time,
            swing_damage,
        })
    }
}
