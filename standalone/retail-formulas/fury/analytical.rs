//! Single target, stationary contribution of Bloodthirst and Raging Blow only.
//! A constrained policy reserves one of three GCDs for Bloodthirst and offers
//! the other two to Raging Blow. Unused opportunities have zero reward.
//! Assumes successful attacks, fixed haste and no opening or execute phase.
//! No other attacks, shared resource spenders, item procs or set bonuses.
use super::{
    equipped::{ItemStats, Precombat},
    Fury, Strike, StrikePlan,
};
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

#[derive(PartialEq)]
pub(super) struct StrikeTerms {
    pub(super) gcd_ms: Ms,
    pub(super) gcd_us: u64,
    // M70 action.cpp:1289 and util/timespan.hpp:132-135 truncate
    // the product before any microsecond or nearest-ms rounding.
    pub(super) hasted_gcd_ms: Ms,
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
    pub(super) opportunist_thirds: u32,
    pub(super) opportunist_factor: f64,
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
        stats: &Precombat,
        weapon_dps: [f64; 2],
    ) -> Result<StrikeTerms, Failure> {
        self.strike_terms_active(race, stats, weapon_dps, false, false)
    }

    /// Direct strikes only, including the two Reckless Abandon replacements.
    /// The caller owns timers, bleed damage, rage and the conditional Hack
    /// and Slash and Thorim's Might factors on the two-hand strike.
    pub(super) fn strike_terms_active(
        &self,
        race: &str,
        stats: &Precombat,
        weapon_dps: [f64; 2],
        recklessness: bool,
        avatar: bool,
    ) -> Result<StrikeTerms, Failure> {
        if weapon_dps.iter().any(|d| !d.is_finite() || *d <= 0.) {
            return Err(Error::Stats.into());
        }
        // sc_warrior.cpp:1099–1103,2766,3007,5071,5237. Recklessness
        // effects 11–13 are enabled together only with Reckless Abandon.
        let replaced = recklessness && self.entry(119139).is_some();
        let (bt_strike, rb_strike, hits) = if replaced {
            (
                Strike::Bloodbath,
                Strike::CrushingBlow,
                [335096, 335098, 335100],
            )
        } else {
            (
                Strike::Bloodthirst,
                Strike::RagingBlow,
                [23881, 96103, 85384],
            )
        };
        let [bt_id, main_id, off_id] = hits;
        let rb_ids = [main_id, off_id];
        let mut crit = stats.crit;
        let mut blow_crit_bonus = 1.;
        if recklessness {
            let reck = self.entry(112281).ok_or(Error::Entry)?;
            crit += shared_modifier(&hits, |hit| {
                reck.effects()
                    .find(|e| e.effect.index == 4)?
                    .critical_chance_delta(hit.id)
            })?;
            if replaced {
                blow_crit_bonus = shared_modifier(&rb_ids, |hit| {
                    reck.effects()
                        .find(|e| e.effect.index == 13)?
                        .critical_bonus_factor(hit.id)
                })?;
            }
        }
        // sc_warrior.cpp:1055,1083,1164–1165. The shared Avatar effect
        // applies once. Fury's effect 7 is movement speed, and the extra
        // Storm Surge effects 9–10 do not target either attack.
        let avatar_factor = if avatar {
            let buff = self.avatar_buff()?;
            shared_modifier(&hits, |hit| {
                buff.effects()
                    .find(|e| e.effect.index == 1)?
                    .amount_factor(hit, false)
            })?
        } else {
            1.
        };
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
            Some(t) => shared_modifier(&hits, |s| {
                t.effects().find_map(|e| e.amount_factor(s, false))
            })?,
            None => 1.,
        };
        let bt = spell(23881).ok_or(Error::Entry)?.timing;
        let rb = spell(85288).ok_or(Error::Entry)?.timing;
        // sc_warrior.cpp:2814,5144. Both pairs share a cooldown object,
        // including a partially recharged strike across aura boundaries.
        if replaced
            && (self.raw(112281, 11) != 335097.
                || self.raw(112281, 12) != f64::from(bt_id)
                || spell(bt_id).ok_or(Error::Entry)?.timing != bt
                || spell(335097).ok_or(Error::Entry)?.timing != rb)
        {
            return Err(Error::Entry.into());
        }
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
        let deft = match self.entry(112292) {
            Some(t) => t
                .effects()
                .find_map(|e| e.critical_chance_delta(bt_id))
                .ok_or(Error::Entry)?,
            None => 0.,
        };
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
        // Crushing Force: the Fury mask enables #3 and #4. M70
        // parse_effects.cpp:1685–1729 only parses P_CRIT_BONUS on
        // percentage modifiers, never on a flat modifier like #4.
        let crushing_force = match self.entry(134226) {
            Some(t) => shared_modifier(&[23881, 335096], |hit| {
                let flat = t.effects().find(|e| e.effect.index == 4)?;
                if flat.effect.op != crate::Op::Flat
                    || flat.effect.id != 1155586
                    || !flat.effect.targets.contains(&hit.id)
                {
                    return None;
                }
                t.effects()
                    .find(|e| e.effect.index == 3)?
                    .amount_factor(hit, false)
            })?,
            None => 1.,
        };
        // Strength of the Mountain, 437068 #4 (sc_spell_data.inc:69237).
        // Its direct targets include Bloodthirst, Bloodbath and the four
        // Rampage hits handled in rampage.rs. The bleed 113344 is separate.
        let mountain = match self.entry(117405) {
            Some(t) => shared_modifier(&[23881, 335096], |s| {
                t.effects()
                    .find(|e| e.effect.index == 4)?
                    .amount_factor(s, false)
            })?,
            None => 1.,
        };
        // StrikePlan includes Spite's direct damage effect. Effect 2 has
        // the same rank override (sc_warrior.cpp:7893–7898) but scales
        // only the bonus part of a critical hit (action.cpp:1397–1409).
        let spite_bonus = match self.entry(112266) {
            Some(t) => shared_modifier(&hits, |hit| {
                t.effects()
                    .find(|e| e.effect.index == 2)?
                    .critical_bonus_factor(hit.id)
            })?,
            None => 1.,
        };
        // Barbaric Training: Fury's passive mask keeps effects 3-6
        // (M70 sc_warrior.cpp:7840-7843). Only #5 and #6 target both
        // hands of Raging Blow and its Reckless Abandon replacement.
        let (training, training_crit) = match self.entry(112209) {
            Some(t) => shared_modifier(&rb_ids, |hit| {
                Some((
                    t.effects()
                        .find(|e| e.effect.index == 5)?
                        .amount_factor(hit, false)?,
                    t.effects()
                        .find(|e| e.effect.index == 6)?
                        .critical_bonus_factor(hit.id)?,
                ))
            })?,
            None => (1., 1.),
        };
        let critical_bonus = critical.bonus() * spite_bonus;
        // Fury disables the first Slayer's Malice effect. The second
        // also applies to Execute's children in execute.rs (M70:7876).
        let malice = match self.entry(117398) {
            Some(t) => shared_modifier(&rb_ids, |hit| {
                t.effects()
                    .find(|e| e.effect.index == 2)?
                    .amount_factor(hit, false)
            })?,
            None => 1.,
        };
        let rb_crit =
            (crit + extra).min(1.) * critical_bonus * bonus * blow_crit_bonus * training_crit;
        let rb_factor = malice * training * (1. + rb_crit);
        // M70 sc_warrior.cpp:1153,8523 and action.cpp:1397–1409.
        // Only the critical excess receives the second modifier. The
        // ratio applies to both hands at any Enrage or strength level.
        let (opportunist_thirds, opportunist_factor) = if self.entry(123770).is_some() {
            self.entry(117411).ok_or(Error::Entry)?;
            let buff = spell(456120).ok_or(Error::Entry)?;
            let Some(Lifetime::Finite(ms)) = buff.timing.duration else {
                return Err(Error::Entry.into());
            };
            let thirds = u32::try_from(ms.checked_mul(3000).ok_or(Error::Overflow)?)
                .map_err(|_| Error::Overflow)?;
            let (amount, critical) = shared_modifier(&rb_ids, |hit| {
                Some((
                    buff.effects().find_map(|e| e.amount_factor(hit, false))?,
                    buff.effects()
                        .find_map(|e| e.critical_bonus_factor(hit.id))?,
                ))
            })?;
            (thirds, amount * (1. + rb_crit * critical) / (1. + rb_crit))
        } else {
            (0, 1.)
        };
        let hit = |id, active| {
            plan.direct(id, active).unwrap()
                * (1. + stats.damage_versatility)
                * dual
                * avatar_factor
        };
        Ok(StrikeTerms {
            gcd_ms,
            gcd_us: (gcd * 1000.).round() as u64,
            hasted_gcd_ms: gcd as Ms,
            duration_us: duration * 1000,
            recharge: charges.recharge_ms,
            ready_debt: (capacity - 1) * charges.recharge_ms,
            enrage: self.trigger_chance(bt_strike, false).ok_or(Error::Entry)?,
            extension_us: [false, true]
                .map(|crit| (self.extension_seconds(true, crit) * 1e6).round() as u64),
            bt_crit: (crit + deft).min(1.),
            bt_critical_factor: 1. + critical_bonus,
            bt_hit: [false, true].map(|active| hit(bt_id, active) * mountain * crushing_force),
            rb_mean: [false, true].map(|active| {
                // sc_warrior.cpp:1105,7834. Effect 2 is registered only during Enrage.
                let conditional = if active { wrath } else { 1. };
                (hit(main_id, active) + hit(off_id, active)) * rb_factor * conditional
            }),
            refund: [false, true].map(|active| self.reset_chance(rb_strike, active).unwrap()),
            opportunist_thirds,
            opportunist_factor,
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

#[cfg(test)]
mod tests {
    use super::*;

    fn close(x: f64, expected: f64) {
        assert!(
            (x - expected).abs() <= 1e-12 * expected.abs().max(1.),
            "{x} vs {expected}"
        );
    }

    #[test]
    fn fourth_rampage_proc_respects_the_millisecond_gcd_boundary() {
        use crate::fury::{dominance::DominanceState, priority::Action};
        let fury = Fury::new(&[(112261, 1), (112265, 1), (112277, 1), (117411, 1)]).unwrap();
        let weapons = [100., 90.];
        for (rating, ready) in [(314., true), (315., false), (316., false)] {
            let item = ItemStats {
                ratings: [0., rating, 0., 0.],
                ..Default::default()
            };
            let stats = fury.precombat("pandaren", &[item], false).unwrap();
            let strikes = fury.strike_terms("pandaren", &stats, weapons).unwrap();
            let dominance = fury
                .dominance(
                    &stats,
                    weapons,
                    CriticalDamage::default(),
                    DominanceState::default(),
                )
                .unwrap();
            let gap = strikes.hasted_gcd_ms;
            assert_eq!(gap >= 1400, ready, "rating {rating}, gcd {gap}");
            let grant = dominance.kernel(Action::Rampage, gap).unwrap();
            let next = dominance.kernel(Action::Bloodthirst, gap).unwrap();
            assert_eq!(next.chance[grant.reset as usize] > 0., ready);
            if rating == 315. {
                assert_eq!(gap, 1399);
                assert_eq!((strikes.gcd_us + 500) / 1000, 1400);
            }
        }
    }

    #[test]
    fn ordinary_strikes_use_only_the_active_fury_aura_effects() {
        let f = Fury::new(&[
            (112281, 1),
            (112285, 1),
            (112292, 1),
            (112296, 2),
            (112259, 1),
            (112255, 1),
        ])
        .unwrap();
        let mut stats = f.precombat("dwarf", &[], false).unwrap();
        stats.strength = 1000.;
        stats.crit = 0.23;
        stats.damage_versatility = 0.07;
        stats.mastery_points = 10.;
        let weapons = [100., 90.];
        let base = f.strike_terms("dwarf", &stats, weapons).unwrap();
        // Independent AP and bonus-only critical multipliers for Live 18428cd.
        let bt = 1600. * 4.24203 * 1.22 * 1.07;
        let rb = (1600. + 0.5 * 1540.) * 2.06998 * 1.22 * 1.07;
        for reck in [false, true] {
            for avatar in [false, true] {
                let t = f
                    .strike_terms_active("dwarf", &stats, weapons, reck, avatar)
                    .unwrap();
                let damage = if avatar { 1.2 } else { 1. };
                let crit = if reck { 0.43 } else { 0.23 };
                close(t.bt_crit, crit + 0.05);
                close(t.bt_critical_factor, 2.04);
                let mean = rb * damage * (1. + (crit + 0.10) * 1.04 * 1.10);
                close(t.rb_mean[0], mean);
                close(t.rb_mean[1], mean * 1.14 * 1.15);
                close(t.bt_hit[0], bt * damage);
                close(t.bt_hit[1], bt * damage * 1.14);
                assert_eq!((t.gcd_us, t.recharge), (base.gcd_us, base.recharge));
                assert_eq!((t.enrage, t.refund), (base.enrage, base.refund));
                assert_eq!(t.extension_us, [500_000, 1_000_000]);
            }
        }
        close(base.bt_hit[0], bt);
        close(base.bt_crit, 0.28);
        stats.crit = 0.85;
        let capped = f
            .strike_terms_active("dwarf", &stats, weapons, true, false)
            .unwrap();
        assert_eq!(capped.bt_crit, 1.);
        close(capped.rb_mean[0], rb * (1. + 1.04 * 1.10));
    }

    #[test]
    fn opportunist_uses_the_two_hand_bonus_at_the_consuming_cast() {
        let f = Fury::new(&[
            (117411, 1),
            (123770, 1),
            (112296, 2),
            (119139, 1),
            (112281, 1),
        ])
        .unwrap();
        let mut stats = f.precombat("dwarf", &[], false).unwrap();
        for crit in [0.2, 0.99] {
            stats.crit = crit;
            for reck in [false, true] {
                let t = f
                    .strike_terms_active("dwarf", &stats, [100., 90.], reck, false)
                    .unwrap();
                let chance = (crit + if reck { 0.30 } else { 0.10 }).min(1.);
                let bonus = 1.04 * 1.10 * if reck { 1.20 } else { 1. };
                let normal = 1. + chance * bonus;
                let proc = 1.10 * (1. + chance * bonus * 1.10);
                close(t.opportunist_factor * normal, proc);
                assert_eq!(t.opportunist_thirds, 24_000_000);
            }
        }
    }

    #[test]
    fn spite_scales_direct_hits_and_only_the_bonus_portion_of_crits() {
        for rank in [1, 2] {
            let f = Fury::new(&[(112266, rank), (112296, 2), (112281, 1)]).unwrap();
            let mut stats = f.precombat("dwarf", &[], false).unwrap();
            stats.strength = 1000.;
            stats.crit = 0.15;
            let spite = 1. + 0.025 * f64::from(rank);
            let bt = 1600. * 4.24203 * 1.22;
            let rb = (1600. + 0.5 * 1540.) * 2.06998 * 1.22;
            for reck in [false, true] {
                let t = f
                    .strike_terms_active("dwarf", &stats, [100., 90.], reck, false)
                    .unwrap();
                let crit = if reck { 0.35 } else { 0.15 };
                close(t.bt_crit, crit);
                close(t.bt_hit[0], bt * spite);
                close(t.bt_critical_factor, 1. + 1.04 * spite);
                // Critical Thinking applies a separate multiplier to RB.
                close(
                    t.rb_mean[0],
                    rb * spite * (1. + (crit + 0.10) * 1.04 * spite * 1.10),
                );
            }
        }
    }

    #[test]
    fn barbaric_training_buffs_both_hands_and_only_the_bonus_portion_of_crits() {
        let mut selected = vec![(112281, 1), (119139, 1), (112266, 2), (112296, 2)];
        let ordinary = Fury::new(&selected).unwrap();
        selected.push((112209, 1));
        let trained = Fury::new(&selected).unwrap();
        let mut stats = trained.precombat("dwarf", &[], false).unwrap();
        stats.strength = 1000.;
        for crit in [0., 0.15, 0.98] {
            stats.crit = crit;
            for reck in [false, true] {
                let strikes = |f: &Fury| {
                    f.strike_terms_active("dwarf", &stats, [100., 90.], reck, false)
                        .unwrap()
                };
                let a = strikes(&ordinary);
                let b = strikes(&trained);
                let (coefficient, chance, bonus) = if reck {
                    (2.48396, crit + 0.30, 1.20)
                } else {
                    (2.06998, crit + 0.10, 1.)
                };
                let base = (1600. + 0.5 * 1540.) * coefficient * 1.22 * 1.05;
                let scale = chance.min(1.) * 1.04 * 1.05 * 1.10 * bonus;
                close(b.rb_mean[0], base * 1.10 * (1. + scale * 1.05));
                close(
                    b.rb_mean[1] / a.rb_mean[1],
                    1.10 * (1. + scale * 1.05) / (1. + scale),
                );
                assert_eq!(b.bt_hit, a.bt_hit);
                assert_eq!(b.bt_critical_factor, a.bt_critical_factor);
                assert_eq!(b.bt_crit, a.bt_crit);
                assert_eq!(b.refund, a.refund);
            }
        }
    }

    #[test]
    fn reckless_abandon_replaces_only_the_active_strikes_and_preserves_charge_terms() {
        let f = Fury::new(&[
            (112281, 1),
            (112285, 1),
            (119139, 1),
            (112240, 2),
            (112255, 1),
            (112259, 1),
            (112266, 2),
            (112268, 1),
            (112292, 1),
            (112296, 2),
            (112299, 2),
            (119112, 1),
            // These factors belong to the caller, including on Crushing Blow.
            (112276, 1),
            (118834, 1),
            (117400, 1),
        ])
        .unwrap();
        let mut stats = f.precombat("dwarf", &[], false).unwrap();
        stats.strength = 1000.;
        stats.crit = 0.23;
        stats.damage_versatility = 0.07;
        stats.mastery_points = 10.;
        stats.attack_haste = 0.8;
        for reck in [false, true] {
            for avatar in [false, true] {
                let t = f
                    .strike_terms_active("dwarf", &stats, [100., 90.], reck, avatar)
                    .unwrap();
                let (bt, rb, crit, blow_bonus) = if reck {
                    (4.45413, 2.48396, 0.43, 1.20)
                } else {
                    (4.24203, 2.06998, 0.23, 1.)
                };
                let common = 1.22 * 1.05 * 1.06 * 1.07 * if avatar { 1.20 } else { 1. };
                let normal = 1600. * bt * common;
                let both = (1600. + 0.5 * 1540.) * rb * common;
                let expected = both * (1. + (crit + 0.10) * 1.04 * 1.05 * 1.10 * blow_bonus);
                close(t.bt_hit[0], normal);
                close(t.bt_hit[1], normal * 1.10 * 1.35);
                close(t.bt_crit, crit + 0.05);
                close(t.bt_critical_factor, 1. + 1.04 * 1.05);
                close(t.rb_mean[0], expected);
                close(t.rb_mean[1], expected * 1.10 * 1.35 * 1.15);
                close(t.enrage, 0.45);
                assert_eq!(
                    (t.duration_us, t.extension_us),
                    (4_000_000, [500_000, 1_000_000])
                );
                assert_eq!(t.refund, [0.25, 0.35]);
                assert_eq!((t.gcd_ms, t.gcd_us), (1500, 1_200_000));
                assert_eq!((t.recharge, t.ready_debt), (8000, 8000));
            }
        }
    }

    #[test]
    fn crushing_force_only_modifies_direct_bloodthirst_and_bloodbath() {
        let mut selected = vec![
            (112281, 1),
            (119139, 1),
            (112266, 2),
            (112209, 1),
            (117400, 1),
            (117405, 1),
        ];
        let ordinary = Fury::new(&selected).unwrap();
        selected.push((134226, 1));
        let trained = Fury::new(&selected).unwrap();
        let stats = trained.precombat("dwarf", &[], false).unwrap();
        let weapons = [100., 90.];
        for reck in [false, true] {
            let strikes = |f: &Fury| {
                f.strike_terms_active("dwarf", &stats, weapons, reck, false)
                    .unwrap()
            };
            let a = strikes(&ordinary);
            let b = strikes(&trained);
            for k in 0..2 {
                close(b.bt_hit[k], a.bt_hit[k] * 1.05);
            }
            assert_eq!(b.rb_mean, a.rb_mean);
            assert_eq!(b.bt_critical_factor, a.bt_critical_factor);
            assert_eq!(b.bt_crit, a.bt_crit);
            assert_eq!(b.enrage, a.enrage);
            let bleed = |f: &Fury| {
                f.bloodbath_bleed("dwarf", &stats, weapons, reck, false)
                    .unwrap()
            };
            assert_eq!(bleed(&ordinary), bleed(&trained));
        }
    }

    #[test]
    fn strength_of_the_mountain_scales_bloodthirst_bloodbath_and_each_rampage_hit_once() {
        use crate::fury::rampage::RampageState;

        let mut entries = vec![
            (117400, 1),
            (112277, 1),
            (112281, 1),
            (119139, 1),
            (112285, 1),
            (112266, 2),
            (112299, 2),
        ];
        let ordinary = Fury::new(&entries).unwrap();
        entries.push((117405, 1));
        let mountain = Fury::new(&entries).unwrap();
        let stats = ordinary.precombat("dwarf", &[], false).unwrap();
        let weapons = [100., 90.];
        for recklessness in [false, true] {
            let strikes = |f: &Fury| {
                f.strike_terms_active("dwarf", &stats, weapons, recklessness, true)
                    .unwrap()
            };
            let a = strikes(&ordinary);
            let b = strikes(&mountain);
            for i in 0..2 {
                close(b.bt_hit[i], 1.25 * a.bt_hit[i]);
            }
            assert_eq!(b.bt_crit, a.bt_crit);
            assert_eq!(b.bt_critical_factor, a.bt_critical_factor);
            assert_eq!(b.enrage, a.enrage);
            assert_eq!(b.rb_mean, a.rb_mean);
            let bleed = |f: &Fury| {
                f.bloodbath_bleed("dwarf", &stats, weapons, recklessness, true)
                    .unwrap()
            };
            assert_eq!(bleed(&mountain), bleed(&ordinary));
            let state = RampageState {
                recklessness,
                avatar: true,
                ..Default::default()
            };
            let rampage = |f: &Fury| {
                f.rampage(&stats, weapons, CriticalDamage::mountain(), state)
                    .unwrap()
            };
            let baseline = rampage(&ordinary);
            let enhanced = rampage(&mountain);
            for i in 0..4 {
                close(enhanced.damage[i], 1.25 * baseline.damage[i]);
            }
        }
    }

    #[test]
    fn replacements_cap_crit_and_require_improved_raging_blow_for_refunds() {
        let f = Fury::new(&[(112281, 1), (119139, 1), (112255, 1)]).unwrap();
        let mut stats = f.precombat("pandaren", &[], false).unwrap();
        stats.strength = 1000.;
        stats.crit = 0.95;
        let t = f
            .strike_terms_active("pandaren", &stats, [100., 90.], true, false)
            .unwrap();
        close(t.bt_crit, 1.);
        close(t.bt_critical_factor, 2.);
        close(t.rb_mean[0], (1600. + 0.5 * 1540.) * 2.48396 * 1.22 * 2.20);
        close(t.enrage, 0.30);
        assert_eq!(t.extension_us, [0, 0]);
        assert_eq!((t.refund, t.ready_debt), ([0., 0.], 0));
    }

    #[test]
    fn absent_actions_and_unsupported_static_builds_fail_closed() {
        let bare = Fury::new(&[]).unwrap();
        let stats = bare.precombat("pandaren", &[], false).unwrap();
        let weapons = [100., 90.];
        for (entry, reck, avatar) in [(112281, true, false), (112285, false, true)] {
            assert!(matches!(
                bare.strike_terms_active("pandaren", &stats, weapons, reck, avatar),
                Err(Failure::Formula(Error::Entry))
            ));
            let f = Fury::new(&[(entry, 1)]).unwrap();
            assert_eq!(
                f.two_strikes("pandaren", &[], false, weapons),
                Err(Failure::UnsupportedTalent(entry))
            );
        }
        let replacement = Fury::new(&[(119139, 1)]).unwrap();
        assert_eq!(
            replacement.two_strikes("pandaren", &[], false, weapons),
            Err(Failure::UnsupportedTalent(119139))
        );
    }
}
