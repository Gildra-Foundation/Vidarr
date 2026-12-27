//! Single target, stationary contribution of Bloodthirst and Raging Blow only.
//! A constrained policy reserves one of three GCDs for Bloodthirst and offers
//! the other two to Raging Blow. Unused opportunities have zero reward.
//! Assumes successful attacks, fixed haste and no opening or execute phase.
//! No other attacks, shared resource spenders, item procs or set bonuses.
use super::{equipped::ItemStats, Fury, Strike, StrikePlan};
use crate::{critical::CriticalDamage, markov, shared_modifier, spell, Error, Lifetime, Ms};

#[derive(Debug, PartialEq)]
pub enum Failure {
    UnsupportedTalent(u32),
    UnsupportedHaste,
    Priority(crate::expression::Error),
    Formula(Error),
    Chain(markov::Error),
}

impl From<Error> for Failure {
    fn from(value: Error) -> Self {
        Self::Formula(value)
    }
}

/// Damage is before target armor. These rates are never total character DPS.
#[derive(Debug, PartialEq)]
pub struct TwoStrikeRates {
    pub bloodthirst_dps: f64,
    pub raging_blow_dps: f64,
    pub bloodthirst_per_second: f64,
    pub raging_blow_per_second: f64,
    pub enrage_uptime: f64,
    pub states: usize,
}

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Default)]
struct State {
    // Wall time at Bloodthirst. Keep extensions in microseconds.
    enrage_us: u64,
    // At the first RB opportunity, unhasted milliseconds to full charges.
    // The next charge is ready when debt <= (capacity - 1) * recharge.
    debt: Ms,
}

pub(super) struct StrikeTerms {
    pub(super) gcd_ms: Ms,
    pub(super) gcd_us: u64,
    pub(super) duration_us: u64,
    pub(super) recharge: Ms,
    pub(super) ready_debt: Ms,
    pub(super) enrage: f64,
    pub(super) extension_us: [u64; 2],
    pub(super) bt_crit: f64,
    pub(super) bt_critical_factor: f64,
    pub(super) bt_hit: [f64; 2],
    pub(super) rb_mean: [f64; 2],
    pub(super) refund: [f64; 2],
}

impl Fury {
    /// The input contains static gear totals and raw main/off-hand weapon DPS.
    /// Only the specified talent effects are active. Never drop unknown entries.
    pub fn two_strikes(
        &self,
        race: &str,
        items: &[ItemStats],
        full_plate: bool,
        weapon_dps: [f64; 2],
    ) -> Result<TwoStrikeRates, Failure> {
        for node in &self.0 {
            match node.talent().entry {
                112224 | 112233 | 112235 | 112248 | 112255 | 112259 | 112266 | 112268 | 112292
                | 112296 | 112299 => (),
                id => return Err(Failure::UnsupportedTalent(id)),
            }
        }
        let stats = self.precombat(race, items, full_plate)?;
        self.strike_terms(race, &stats, weapon_dps)?.rates()
    }

    /// Compiled once for a fixed set of buffs. Branch policies supply their
    /// own readiness and resource conditions.
    pub(super) fn strike_terms(
        &self,
        race: &str,
        stats: &super::equipped::Precombat,
        weapon_dps: [f64; 2],
    ) -> Result<StrikeTerms, Failure> {
        if weapon_dps.iter().any(|d| !d.is_finite() || *d <= 0.) {
            return Err(Error::Stats.into());
        }
        let critical = if race == "dwarf" {
            CriticalDamage::mountain()
        } else {
            CriticalDamage::default()
        };
        // player_t::composite_weapon_attack_power_by_type, Live 18428cd.
        let factor = self.power_factor();
        let [mh, oh] =
            weapon_dps.map(|d| (stats.strength * factor + (6. * d).trunc() * factor).round());
        let rank = |id| self.entry(id).map_or(0, |t| t.rank());
        let extra_mastery = if self.entry(119112).is_some() {
            super::raw(184362, 5)
        } else {
            0.
        };
        let plan = StrikePlan::prepare(
            mh,
            oh,
            stats.mastery_points + extra_mastery,
            rank(112266),
            rank(112299),
        )?;
        let dual = match self.entry(112240) {
            Some(t) => shared_modifier(&[23881, 96103, 85384], |s| {
                t.effects().find_map(|e| e.amount_factor(s, false))
            })?,
            None => 1.,
        };
        let bt = spell(23881).ok_or(Error::Entry)?.timing;
        let rb = spell(85288).ok_or(Error::Entry)?.timing;
        let gcd_ms = bt.gcd_ms.ok_or(Error::Entry)?;
        if rb.gcd_ms != Some(gcd_ms) || bt.cooldown_ms != Some(3 * gcd_ms) {
            return Err(Error::Entry.into());
        }
        // The common haste factor cancels from the charge balance only above
        // the GCD floor. Round one GCD once to preserve the 3:1 ratio.
        let gcd = gcd_ms as f64 * stats.attack_haste;
        if gcd < 750. {
            return Err(Failure::UnsupportedHaste);
        }
        let Lifetime::Finite(duration) = spell(184362)
            .ok_or(Error::Entry)?
            .timing
            .duration
            .ok_or(Error::Entry)?
        else {
            return Err(Error::Entry.into());
        };
        let charges = rb.charges.ok_or(Error::Entry)?;
        let capacity = u64::from(charges.count) + self.raw(112259, 1) as u64;
        let rb_ids = [96103, 85384];
        let (extra, bonus) = match self.entry(112296) {
            Some(t) => shared_modifier(&rb_ids, |s| {
                Some((
                    t.effects().find_map(|e| e.critical_chance_delta(s.id))?,
                    t.effects().find_map(|e| e.critical_bonus_factor(s.id))?,
                ))
            })?,
            None => (0., 1.),
        };
        let wrath = match self.entry(112255) {
            Some(t) => shared_modifier(&rb_ids, |s| {
                t.effects().find_map(|e| e.amount_factor(s, false))
            })?,
            None => 1.,
        };
        let rb_factor = 1. + (stats.crit + extra).min(1.) * critical.bonus() * bonus;
        let hit =
            |id, active| plan.direct(id, active).unwrap() * (1. + stats.damage_versatility) * dual;
        Ok(StrikeTerms {
            gcd_ms,
            gcd_us: (gcd * 1000.).round() as u64,
            duration_us: duration * 1000,
            recharge: charges.recharge_ms,
            ready_debt: (capacity - 1) * charges.recharge_ms,
            enrage: self
                .trigger_chance(Strike::Bloodthirst, false)
                .ok_or(Error::Entry)?,
            extension_us: [false, true]
                .map(|crit| (self.extension_seconds(true, crit) * 1e6).round() as u64),
            bt_crit: (stats.crit + self.raw(112292, 1) / 100.).min(1.),
            bt_critical_factor: critical.expected(1.),
            bt_hit: [false, true].map(|active| hit(23881, active)),
            rb_mean: [false, true].map(|active| {
                // sc_warrior.cpp:1105,7834. Effect 2 is registered only during Enrage.
                let conditional = if active { wrath } else { 1. };
                (hit(96103, active) + hit(85384, active)) * rb_factor * conditional
            }),
            refund: [false, true]
                .map(|active| self.reset_chance(Strike::RagingBlow, active).unwrap()),
        })
    }
}

impl StrikeTerms {
    // Each term is (probability, net recharge cost, casts). A refund leaves
    // partial progress on the older charge intact.
    fn charge_law(&self, debt: Ms, active: bool) -> [(f64, Ms, f64); 2] {
        if debt > self.ready_debt {
            return [(1., 0, 0.), (0., 0, 0.)];
        }
        let p = self.refund[active as usize];
        [(p, 0, 1.), (1. - p, self.recharge, 1.)]
    }

    fn row(&self, state: State) -> Vec<markov::Outcome<State, 5>> {
        let mut row = Vec::with_capacity(16);
        let period = 3 * self.gcd_us;
        let hit = self.bt_hit[usize::from(state.enrage_us > 0)];
        // Sum the joint law conditional on the old buff and charge balance.
        // BT damage precedes the proc. Deft Experience follows the refresh.
        for (crit, pc) in [(false, 1. - self.bt_crit), (true, self.bt_crit)] {
            let bt_damage = hit * if crit { self.bt_critical_factor } else { 1. };
            for (base, pe) in [
                (state.enrage_us, 1. - self.enrage),
                (self.duration_us, self.enrage),
            ] {
                let buff = if base == 0 {
                    0
                } else {
                    base + self.extension_us[crit as usize]
                };
                let a = buff > self.gcd_us;
                let b = buff > 2 * self.gcd_us;
                for (p, cost, casts) in self.charge_law(state.debt, a) {
                    if p == 0. {
                        continue;
                    }
                    let second = (state.debt + cost).saturating_sub(self.gcd_ms);
                    for (q, extra, other) in self.charge_law(second, b) {
                        if q == 0. {
                            continue;
                        }
                        row.push(markov::Outcome {
                            probability: pc * pe * p * q,
                            next: State {
                                enrage_us: buff.saturating_sub(period),
                                debt: (second + extra).saturating_sub(2 * self.gcd_ms),
                            },
                            seconds: period as f64 / 1e6,
                            rewards: [
                                bt_damage,
                                casts * self.rb_mean[a as usize] + other * self.rb_mean[b as usize],
                                1.,
                                casts + other,
                                buff.min(period) as f64 / 1e6,
                            ],
                        });
                    }
                }
            }
        }
        row
    }

    fn rates(&self) -> Result<TwoStrikeRates, Failure> {
        let solution =
            markov::stationary(State::default(), |s| self.row(s)).map_err(Failure::Chain)?;
        let [bloodthirst_dps, raging_blow_dps, bloodthirst_per_second, raging_blow_per_second, enrage_uptime] =
            solution.rates;
        Ok(TwoStrikeRates {
            bloodthirst_dps,
            raging_blow_dps,
            bloodthirst_per_second,
            raging_blow_per_second,
            enrage_uptime,
            states: solution.probabilities.len(),
        })
    }
}
