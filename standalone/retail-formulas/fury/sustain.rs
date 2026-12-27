//! Stationary Fury resource control. Two synchronized weapons are the only
//! generators. Spend on Rampage as soon as both grants together meet its cost.
//! No other GCDs, buffs changing attack speed, item effects or target armor.
//! This is an isolated balance check, never the DPS of a complete build.
use super::{analytical::Failure, auto_attacks::Active, equipped::ItemStats, rage::Rage, Fury};
use crate::{critical::CriticalDamage, markov, spell, stock::Weapon, Error, Ms};

#[derive(Debug)]
pub struct Sustain {
    pub weapon_dps: f64,
    pub rampage_dps: f64,
    pub uses_per_second: f64,
    pub enrage_uptime: f64,
    pub generated_per_second: f64,
    pub refunded_per_second: f64,
    pub wasted_per_second: f64,
    pub spent_per_second: f64,
    pub states: usize,
}

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Default)]
struct State {
    rage: Rage,
    enrage_ms: Ms,
}

impl Fury {
    pub fn rampage_sustain(
        &self,
        race: &str,
        items: &[ItemStats],
        full_plate: bool,
        weapons: [&Weapon; 2],
    ) -> Result<Sustain, Failure> {
        for entry in &self.0 {
            match entry.talent().entry {
                112182 | 112185 | 112216 | 112233 | 112235 | 112240 | 112245 | 112272 | 112277
                | 119112 | 134031 | 134033 => (),
                id => return Err(Failure::UnsupportedTalent(id)),
            }
        }
        let stats = self.precombat(race, items, full_plate)?;
        let hands = |enraged| {
            self.auto_attacks(
                race,
                &stats,
                weapons,
                Active {
                    enraged,
                    berserker_stance: self.entry(112182).is_some(),
                    ..Default::default()
                },
            )
        };
        let normal = hands(false)?;
        let enraged = hands(true)?;
        let seconds = normal.main.interval_seconds;
        let interval = (seconds * 1000.).round() as Ms;
        let gcd = spell(184367)
            .ok_or(Error::Entry)?
            .timing
            .gcd_ms
            .ok_or(Error::Entry)?;
        if seconds != normal.off.interval_seconds
            || seconds != enraged.main.interval_seconds
            || seconds != enraged.off.interval_seconds
            || interval < gcd
        {
            return Err(Error::Stats.into());
        }
        let crit = if race == "dwarf" {
            CriticalDamage::mountain()
        } else {
            CriticalDamage::default()
        };
        let rampage = self.rampage(&stats, weapons.map(|w| w.dps), crit, Default::default())?;
        let rules = self.rage_rules(false)?;
        let zero = Rage::default();
        let cost = Rage::from_points(rampage.cost)?;
        let refund = Rage::from_points(rampage.refund)?;
        let damage = rampage.expected_damage();
        let p = rampage.refund_chance;
        let pairs = [normal.joint(), enraged.joint()];
        // The law depends on both hand results in the same Enrage state.
        // Taking a mean rage grant first would bias threshold crossings.
        let result = markov::stationary(State::default(), |s| {
            let mut row = Vec::with_capacity(18);
            for pair in &pairs[usize::from(s.enrage_ms > 0)] {
                if pair.probability == 0. {
                    continue;
                }
                let grant = Rage::from_points(pair.rage).expect("two validated weapon grants");
                let gained = rules
                    .balance(s.rage, zero, grant)
                    .expect("capped state")
                    .expect("free grant");
                let cast = gained.remaining >= cost;
                let active = if cast { rampage.enrage_ms } else { s.enrage_ms };
                let spend = if cast { cost } else { zero };
                let chance = if cast { p } else { 0. };
                for (probability, returned) in [(1. - chance, zero), (chance, refund)] {
                    if probability == 0. {
                        continue;
                    }
                    let paid = rules
                        .balance(gained.remaining, spend, returned)
                        .expect("capped state")
                        .expect("cost checked before refunds");
                    row.push(markov::Outcome {
                        next: State {
                            rage: paid.remaining,
                            enrage_ms: active.saturating_sub(interval),
                        },
                        seconds,
                        probability: pair.probability * probability,
                        rewards: [
                            pair.damage,
                            if cast { damage } else { 0. },
                            f64::from(cast),
                            active.min(interval) as f64 / 1000.,
                            grant.points(),
                            returned.points(),
                            gained.wasted.points() + paid.wasted.points(),
                            spend.points(),
                        ],
                    });
                }
            }
            row
        })
        .map_err(Failure::Chain)?;
        let [weapon_dps, rampage_dps, uses_per_second, enrage_uptime, generated_per_second, refunded_per_second, wasted_per_second, spent_per_second] =
            result.rates;
        Ok(Sustain {
            weapon_dps,
            rampage_dps,
            uses_per_second,
            enrage_uptime,
            generated_per_second,
            refunded_per_second,
            wasted_per_second,
            spent_per_second,
            states: result.probabilities.len(),
        })
    }
}
