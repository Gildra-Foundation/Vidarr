//! Stationary Fury white attacks on one +3 PvE boss from behind (Live 18428cd).
//! Both weapons stay in range. Damage is before armor and target debuffs,
//! rage is before the cap. No opening offset, extra attacks or item effects.
//! The caller owns buff state, including any later Wild Strikes proc on a crit.
pub mod wild;
use super::{equipped::Precombat, haste::Buffs, raw, Fury};
use crate::{critical::CriticalDamage, spell, stock::Weapon, Error, Op, Stats, Value};

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Active {
    pub enraged: bool,
    pub berserker_stance: bool,
    pub recklessness: bool,
    pub avatar: bool,
    /// The temporary attack speed buff. Precombat already includes passive haste.
    pub wild_strikes: bool,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ResultKind {
    Miss,
    Hit,
    Crit,
}

/// Conditional damage (mean over weapon range) and rage for this result.
/// Neither amount has yet been multiplied by its probability.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Outcome {
    pub kind: ResultKind,
    pub probability: f64,
    pub damage: f64,
    pub rage: f64,
}

impl Outcome {
    /// Recklessness multiplies the rounded tenths by 1.5.
    pub fn rage_twentieths(self) -> u32 {
        (self.rage * 20.).round() as u32
    }
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Pair {
    pub main: ResultKind,
    pub off: ResultKind,
    pub probability: f64,
    pub damage: f64,
    pub rage: f64,
}

impl Pair {
    pub fn rage_twentieths(self) -> u32 {
        (self.rage * 20.).round() as u32
    }
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Hand {
    pub interval_seconds: f64,
    /// Single attack table in Miss, Hit, Crit order. Includes zero-probability rows.
    pub outcomes: [Outcome; 3],
}

impl Hand {
    pub fn dps(&self) -> f64 {
        self.outcomes
            .iter()
            .map(|o| o.probability * o.damage)
            .sum::<f64>()
            / self.interval_seconds
    }

    pub fn rage_per_second(&self) -> f64 {
        self.outcomes
            .iter()
            .map(|o| o.probability * o.rage)
            .sum::<f64>()
            / self.interval_seconds
    }
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct AutoAttacks {
    pub main: Hand,
    pub off: Hand,
}

impl AutoAttacks {
    /// One attack per hand, independent conditional on the *same* fixed state.
    /// No assumption that the hands are synchronized or have equal periods.
    /// For a mixture of buff states, weight the joint tables after this step.
    pub fn joint(&self) -> [Pair; 9] {
        std::array::from_fn(|i| {
            let m = self.main.outcomes[i / 3];
            let o = self.off.outcomes[i % 3];
            Pair {
                main: m.kind,
                off: o.kind,
                probability: m.probability * o.probability,
                damage: m.damage + o.damage,
                rage: m.rage + o.rage,
            }
        })
    }

    pub fn dps(&self) -> f64 {
        self.main.dps() + self.off.dps()
    }

    pub fn rage_per_second(&self) -> f64 {
        self.main.rage_per_second() + self.off.rage_per_second()
    }
}

impl Fury {
    /// Avatar scales only the damage of a white contact. Neither its
    /// hit table nor its rage or Wild Strikes outcomes depend on it.
    pub(super) fn white_avatar_factor(&self) -> Result<f64, Error> {
        let bonus = self
            .avatar_buff()?
            .effects()
            .find(|e| e.effect.index == 3)
            .ok_or(Error::Entry)?;
        Ok(1. + bonus.raw() / 100.)
    }

    /// Local contribution, not a coverage check for the rest of the build.
    /// Pass this build's unbuffed level-90 precombat stats and [main, off].
    /// Active buffs other than Enrage require the corresponding selected talent.
    pub fn auto_attacks(
        &self,
        race: &str,
        stats: &Precombat,
        weapons: [&Weapon; 2],
        active: Active,
    ) -> Result<AutoAttacks, Error> {
        self.auto_attacks_with_buffs(race, stats, weapons, active, Buffs::default())
    }

    /// The caller supplies one joint snapshot, including the actual
    /// Frenzy count. Never average haste before rounding a weapon period.
    pub fn auto_attacks_with_buffs(
        &self,
        race: &str,
        stats: &Precombat,
        weapons: [&Weapon; 2],
        active: Active,
        buffs: Buffs,
    ) -> Result<AutoAttacks, Error> {
        let critical = match self.race_id(race)? {
            3 => CriticalDamage::mountain(),
            _ => CriticalDamage::default(),
        };
        if [
            stats.strength,
            stats.attack_power,
            stats.crit,
            stats.attack_haste,
            stats.mastery_points,
            stats.damage_versatility,
        ]
        .iter()
        .any(|v| !v.is_finite() || *v < 0.)
            || stats.attack_haste == 0.
        {
            return Err(Error::Stats);
        }
        let has = |entry| self.entry(entry).is_some();
        let speed = self.haste_rules()?.speed(stats, active, buffs)?;

        // player.cpp:1626,1656 and attack.cpp:83,189,267,424. Player hit
        // cancels 3% base + 3*1.5% level penalty. No glances at +3.
        // sc_warrior.cpp melee_t: dual wield costs 19% until Focus in Chaos.
        let miss = if active.enraged && has(112272) {
            0.
        } else {
            0.19
        };
        // One table: a miss occupies space before crit. Recklessness #4
        // affects listed abilities only (parse_effects.cpp:1663-1682).
        let crit = stats.crit.min(1. - miss);
        let hit = 1. - miss - crit;

        let period = speed.swing_time;
        let mut damage = (1. + stats.damage_versatility)
            * (1. + raw(137050, 5) / 100.)
            * (1. + self.raw(112240, 3) / 100.);
        if active.enraged {
            // sc_warrior.cpp:1080,9604-9608; parse_effects.cpp:1053,1262.
            // Powerful Enrage grants mastery points, Frenzied Enrage haste.
            let extra = if has(119112) { raw(184362, 5) } else { 0. };
            let mastery = spell(76856)
                .ok_or(Error::Entry)?
                .effects()
                .find(|e| e.effect.index == 3)
                .ok_or(Error::Entry)?;
            let Value::Number(Op::Mastery, bonus) = mastery.evaluate(Stats {
                mastery_points: stats.mastery_points + extra,
                ..Stats::default()
            })?
            else {
                return Err(Error::Entry);
            };
            damage *= 1. + bonus;
        }
        if active.berserker_stance {
            damage *= 1. + self.raw(112182, 1) / 100.;
        }
        if active.avatar {
            damage *= self.white_avatar_factor()?;
        }
        damage *= speed.swing_damage;

        // action.cpp:1420,1507-1530,2824; player.cpp:5116. White hits use
        // NO_WEAPON AP plus the weapon range scaled by the AP multiplier.
        // Precombat displays floor(strength * multiplier); damage uses round.
        let power_factor = self.power_factor();
        let scaled = stats.strength * power_factor;
        let ap = stats.attack_power + (scaled.round() - scaled.floor());
        let fury_rage = 1. + raw(137050, 6) / 100.;
        let war_machine = 1. + self.raw(112185, 3) / 100.;
        let generator = self.rage_rules(active.recklessness)?.generator_factor;

        let hand = |weapon: &Weapon, slot: f64| -> Result<Hand, Error> {
            let ms = (weapon.speed * 1000.).round();
            if [weapon.min, weapon.max, weapon.speed, weapon.dps]
                .iter()
                .any(|v| !v.is_finite() || *v < 0.)
                || weapon.max < weapon.min
                || weapon.max == 0.
                || weapon.dps == 0.
                || ms < 1.
                || (ms * 0.001 - weapon.speed).abs() > 1e-9
            {
                return Err(Error::Stats);
            }
            // action.cpp:1248 rounds the recurring interval to milliseconds.
            let interval_seconds = (ms * period).round() * 0.001;
            if interval_seconds <= 0. || !interval_seconds.is_finite() {
                return Err(Error::Stats);
            }
            let speed = ms * 0.001;
            let average = (weapon.min + weapon.max) * 0.5;
            let normal = (power_factor * average + speed * (1. / 6.) * ap) * slot * damage;
            let doubled = normal * (1. + critical.bonus());
            // melee_t::trigger_rage_gain and warrior_t::resource_gain.
            // Unhasted speed, no crit bonus for Fury. util::round(x, 1)
            // follows the hand penalty and War Machine, before Recklessness.
            let base = speed * 1.75 * fury_rage * slot * war_machine;
            let rage = (base * 10. + 0.5).floor() * 0.1 * generator;
            if !doubled.is_finite() || rage * 20. > f64::from(u16::MAX / 2) {
                return Err(Error::Overflow);
            }
            Ok(Hand {
                interval_seconds,
                outcomes: [
                    Outcome {
                        kind: ResultKind::Miss,
                        probability: miss,
                        damage: 0.,
                        rage: 0.,
                    },
                    Outcome {
                        kind: ResultKind::Hit,
                        probability: hit,
                        damage: normal,
                        rage,
                    },
                    Outcome {
                        kind: ResultKind::Crit,
                        probability: crit,
                        damage: doubled,
                        rage,
                    },
                ],
            })
        };
        let result = AutoAttacks {
            main: hand(weapons[0], 1.)?,
            off: hand(weapons[1], 0.5)?,
        };
        if !result.dps().is_finite()
            || !(result.main.outcomes[2].damage + result.off.outcomes[2].damage).is_finite()
        {
            return Err(Error::Overflow);
        }
        Ok(result)
    }
}
