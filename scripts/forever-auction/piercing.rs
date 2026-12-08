//! Level 60, zero resistance only. See WoWSims 3e8c0ec, sim/core/spell_resistances.go.
//! Only enabled on explicitly translated single-swap presets. The item envelope
//! contains the total for the resulting loadout, including any retained gear.
use crate::rng::PyRandom;

#[derive(Clone, Debug, Default)]
pub struct Counts {
    pub rolls: [u64; 3],
    pub skipped: u64,
    pub unknown: Option<String>,
}

pub struct Piercing {
    chance: f64,
    rng: PyRandom,
    pub counts: Counts,
}

pub fn chance(points: u64) -> f64 {
    let a = points as f64 / (points as f64 + 499.0);
    if a < 0.01 {
        0.0
    } else {
        a
    }
}

pub fn tenths(a: f64, roll: f64) -> usize {
    // All supported loadouts lie in the first interval (a <= 0.1).
    let zero = 1.0 - 7.5 * a;
    if roll < zero {
        0
    } else if roll < zero + 5.0 * a {
        1
    } else {
        2
    }
}

impl Piercing {
    pub fn new(points: u64, seed: i64) -> Option<Box<Self>> {
        let a = chance(points);
        (a > 0.0).then(|| {
            Box::new(Self {
                chance: a,
                // A separate stream keeps hit, crit and proc rolls paired.
                rng: PyRandom::new(seed.unsigned_abs() ^ 0x5350_454c_4c50),
                counts: Counts::default(),
            })
        })
    }

    pub fn multiplier(&mut self, name: &str, school: &str, periodic: bool) -> f64 {
        // Ignite already carries modified crit damage. Ordinary ticks cannot
        // gain damage from negative resistance. Pyroblast ticks use full rolls.
        match (school, name, periodic) {
            ("fire", "Ignite" | "Fireball", true) | ("physical" | "holy", _, _) => {
                self.counts.skipped += 1;
                return 1.0;
            }
            ("fire", "Fireball" | "Fire Blast" | "Scorch", false) | ("fire", "Pyroblast", _) => {}
            _ => {
                self.counts.unknown = Some(format!("{school}/{name}/{periodic}"));
                return 1.0;
            }
        }
        let step = tenths(self.chance, self.rng.random());
        self.counts.rolls[step] += 1;
        1.0 + 0.1 * step as f64
    }
}
