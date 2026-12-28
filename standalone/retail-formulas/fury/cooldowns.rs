//! Fury's two instant, non-damaging cooldowns in Live 18428cd. Both
//! derive from warrior_spell_t, so neither attempts Sudden Death or
//! Slayer's Strike (sc_warrior.cpp:1630–1719). Neither sets use_off_gcd:
//! in the default APL, check readiness at the normal decision and repeat
//! selection with the new buff at the same time (player.cpp:4351,6984).
//! Single-target Slayer uses only Recklessness (line 47). Thane checks
//! Recklessness and then Avatar before the first attack (lines 85–87).
use super::{rage::Rage, Fury};
use crate::{spell, Cost, Error, Lifetime, Ms, Op, Stats, Value};

/// One manual activation from an inactive aura, without item effects.
/// Both timers use wall time. Apply the uncapped grant before the new
/// aura. Subsequent damage and rage use the attack-specific formulas.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Cooldown {
    pub cooldown_ms: Ms,
    pub duration_ms: Ms,
    pub rage: Rage,
    /// Simultaneous stacks granted on a manual Recklessness.
    pub berserk_stacks: u8,
    /// Snap Induction grants one charge without resetting Thunder Clap.
    pub snap_induction: bool,
    /// Added once by Thunder Blast while Avatar is already active.
    pub blast_extension_ms: Ms,
    /// Manual Avatar only. A nonzero grant also resets the shared
    /// Thunder Clap/Blast cooldown before the next APL decision.
    pub storm_charges: u8,
    /// Duration per successful Lightning Strike check. No charges or
    /// cooldown reset on these background applications.
    pub storm_duration_ms: Ms,
}

impl Fury {
    fn activation(&self, entry: u32, id: u32, energize: u16) -> Result<Cooldown, Error> {
        // Anger Management shortens both cooldowns on rage expenditure
        // (sc_warrior.cpp:1512–1516). A fixed timer would be incorrect.
        if self.entry(134032).is_some()
            || self.entry(entry).ok_or(Error::Entry)?.talent().spell != id
        {
            return Err(Error::Entry);
        }
        let cast = spell(id).ok_or(Error::Entry)?;
        let t = cast.timing;
        // sc_spell_data.inc:93,3513 have zero cast time and GCD. Zero
        // fields are omitted in the extracted records. Warrior 137047
        // #2 cannot haste a zero GCD (action.cpp:1278).
        let (Some(cooldown_ms), Some(Lifetime::Finite(duration_ms))) = (t.cooldown_ms, t.duration)
        else {
            return Err(Error::Entry);
        };
        if cast.cost != Cost::Absent
            || t.cast_ms.unwrap_or(0) != 0
            || t.gcd_ms.unwrap_or(0) != 0
            || t.charges.is_some()
            || cooldown_ms <= duration_ms
            || duration_ms == 0
        {
            return Err(Error::Entry);
        }
        let grant = cast
            .effects()
            .find(|e| e.effect.index == energize && e.effect.resource == "rage")
            .ok_or(Error::Entry)?;
        let Value::Number(Op::Resource, points) = grant.evaluate(Stats::default())? else {
            return Err(Error::Entry);
        };
        Ok(Cooldown {
            cooldown_ms,
            duration_ms,
            rage: Rage::from_points(points)?,
            berserk_stacks: 0,
            snap_induction: false,
            blast_extension_ms: 0,
            storm_charges: 0,
            storm_duration_ms: 0,
        })
    }

    // Trait node 110412 stores a prefix across three distinct entries.
    // The total number of points alone cannot validate a numeric loadout.
    pub(super) fn berserker_rank(&self) -> Result<u8, Error> {
        let rank = |id| self.entry(id).map_or(0, |e| e.rank());
        match (rank(137004), rank(137003), rank(137002)) {
            (0, 0, 0) => Ok(0),
            (1, n @ 0..=2, 0) => Ok(n + 1),
            (1, 2, 1) => Ok(4),
            _ => Err(Error::Entry),
        }
    }

    /// sc_warrior.cpp:7143–7175. Reckless Abandon's grant is included here,
    /// but replacing Bloodthirst and Raging Blow is the caller's responsibility.
    pub fn recklessness_cooldown(&self) -> Result<Cooldown, Error> {
        let mut cast = self.activation(112281, 1719, 3)?;
        if self.berserker_rank()? == 4 {
            let talent = self.entry(137002).ok_or(Error::Entry)?;
            let duration = talent
                .effects()
                .find(|e| {
                    e.effect.index == 1
                        && e.effect.id == 1281056
                        && e.effect.targets.contains(&1719)
                })
                .ok_or(Error::Entry)?;
            let ms = cast.duration_ms as f64 * (1. + duration.raw() / 100.);
            let stacks = self.raw(137002, 2);
            if !(1. ..cast.cooldown_ms as f64).contains(&ms)
                || ms.fract() != 0.
                || !(1. ..=u8::MAX as f64).contains(&stacks)
                || stacks.fract() != 0.
            {
                return Err(Error::Entry);
            }
            cast.duration_ms = ms as Ms;
            cast.berserk_stacks = stacks as u8;
        }
        if let Some(talent) = self.entry(119139) {
            // The constructor replaces energize_amount and switches to
            // ON_CAST. warrior_spell_t::execute grants it before triggering
            // the aura, so the new 1.5x generator factor cannot apply.
            let grant = talent
                .effects()
                .find(|e| {
                    e.effect.index == 1
                        && e.effect.op == Op::Flat
                        && e.effect.targets.contains(&1719)
                })
                .ok_or(Error::Entry)?;
            cast.rage = Rage::from_points(grant.raw() / 10.)?;
        }
        if let Some(snap) = self.entry(118833) {
            // sc_warrior.cpp:7170 triggers 435615 once after the new
            // Recklessness aura, even without the resource modifier.
            if [112205, 117400, 117382]
                .iter()
                .any(|id| self.entry(*id).is_none())
                || self.entry(117394).is_some()
                || snap.talent().spell != 456270
                || !snap
                    .effects()
                    .any(|e| e.effect.index == 1 && e.effect.trigger == 435615)
            {
                return Err(Error::Entry);
            }
            cast.snap_induction = true;
        }
        Ok(cast)
    }

    /// sc_warrior.cpp:1810–1836,4044. Avatar of the Storm also grants
    /// Thunder Blast and resets Thunder Clap. Capacitance extends Avatar.
    pub fn avatar_cooldown(&self) -> Result<Cooldown, Error> {
        let mut cast = self.activation(112285, 107574, 2)?;
        if let Some(storm) = self.entry(117402) {
            // sc_warrior.cpp:1774–1791,1825–1835,2386–2389,7864–7866.
            // Fury disables effect #4. The proc reads the base seconds
            // of #3 and uses the same zero-resource spell as a hard cast.
            let charges = self.raw(117402, 1);
            let seconds = self.raw(117402, 3);
            if storm.talent().spell != 437134
                || [112205, 117400, 117382]
                    .iter()
                    .any(|id| self.entry(*id).is_none())
                || cast.rage != Rage::default()
                || !(1. ..=u8::MAX as f64).contains(&charges)
                || charges.fract() != 0.
                || !(1. ..cast.duration_ms as f64 / 1000.).contains(&seconds)
                || seconds.fract() != 0.
                || !(0. ..=100.).contains(&self.raw(117402, 2))
            {
                return Err(Error::Entry);
            }
            cast.storm_charges = charges as u8;
            cast.storm_duration_ms = seconds as Ms * 1000;
        }
        if let Some(cap) = self.entry(136068) {
            if cap.talent().spell != 1270724
                || [112205, 117400, 117382]
                    .iter()
                    .any(|id| self.entry(*id).is_none())
            {
                return Err(Error::Entry);
            }
            let effect = cap
                .effects()
                .find(|e| e.effect.index == 1 && e.effect.op == Op::Seconds)
                .ok_or(Error::Entry)?;
            let ms = effect.raw();
            if !(1. ..cast.duration_ms as f64).contains(&ms) || ms.fract() != 0. {
                return Err(Error::Entry);
            }
            cast.blast_extension_ms = ms as Ms;
        }
        Ok(cast)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn single_target_lists_differ_on_avatar_and_check_the_bladestorm_timer() {
        use crate::fury::priority::{Action::*, Branch, Conditions, Priority};
        let slayer = Priority::prepare(Branch::Slayer).unwrap();
        let thane = Priority::prepare(Branch::Thane).unwrap();
        let state = Conditions {
            rage: 85.,
            enrage_remains: 3.,
            sudden_death: true,
            ..Default::default()
        };
        let ready = |a| matches!(a, Recklessness | Avatar | Rampage | Execute);
        for policy in [&slayer, &thane] {
            assert_eq!(policy.choose(state, ready).unwrap(), Some(Recklessness));
        }
        // sc_warrior.cpp:7946 registers the timer even without the talent.
        // cooldown.cpp:551 checks up(), independently of action eligibility.
        let active = Conditions {
            recklessness: true,
            bladestorm_ready: true,
            ..state
        };
        let attacks = |a| matches!(a, Avatar | Rampage | Execute);
        assert_eq!(thane.choose(active, attacks).unwrap(), Some(Avatar));
        assert_eq!(slayer.choose(active, attacks).unwrap(), Some(Rampage));
        let locked = Conditions {
            bladestorm_ready: false,
            ..active
        };
        assert_eq!(slayer.choose(locked, attacks).unwrap(), Some(Execute));
    }

    #[test]
    fn both_live_spells_have_no_gcd_and_no_hasted_recharge() {
        let fury = Fury::new(&[(112281, 1), (112285, 1)]).unwrap();
        let warrior = spell(137047).unwrap();
        for (id, cast, duration_ms) in [
            (1719, fury.recklessness_cooldown().unwrap(), 12_000),
            (107574, fury.avatar_cooldown().unwrap(), 20_000),
        ] {
            assert_eq!(
                cast,
                Cooldown {
                    cooldown_ms: 90_000,
                    duration_ms,
                    rage: Rage::default(),
                    berserk_stacks: 0,
                    snap_induction: false,
                    blast_extension_ms: 0,
                    storm_charges: 0,
                    storm_duration_ms: 0,
                }
            );
            let haste = |index| {
                warrior
                    .effects()
                    .find(|e| e.effect.index == index)
                    .unwrap()
                    .effect
                    .targets
                    .contains(&id)
            };
            assert!(!haste(1)); // Hasted Cooldown Duration
            assert!(haste(2)); // Hasted Global Cooldown
            assert_eq!(spell(id).unwrap().timing.gcd_ms, None);
        }
    }

    #[test]
    fn reckless_abandon_grants_once_before_the_buff_and_cap() {
        let fury = Fury::new(&[(112281, 1), (119139, 1)]).unwrap();
        let cast = fury.recklessness_cooldown().unwrap();
        assert_eq!(cast.rage.points(), 50.);
        let rules = fury.rage_rules(true).unwrap();
        assert_eq!(rules.generator_factor, 1.5);
        let balance = rules
            .balance(Rage::from_points(70.).unwrap(), Rage::default(), cast.rage)
            .unwrap()
            .unwrap();
        assert_eq!(balance.remaining.points(), 100.);
        assert_eq!(balance.wasted.points(), 20.);
    }

    #[test]
    fn snap_induction_is_independent_of_reckless_abandon() {
        let mut entries = vec![
            (112281, 1),
            (112205, 1),
            (117400, 1),
            (117382, 1),
            (118833, 1),
        ];
        for expected in [0., 50.] {
            if expected > 0. {
                entries.push((119139, 1));
            }
            let cast = Fury::new(&entries)
                .unwrap()
                .recklessness_cooldown()
                .unwrap();
            assert!(cast.snap_induction);
            assert_eq!(cast.rage.points(), expected);
        }
    }

    #[test]
    fn storm_splits_manual_charges_and_background_duration_for_fury() {
        let talents = [
            (112285, 1),
            (112205, 1),
            (117400, 1),
            (117382, 1),
            (117402, 1),
            (136068, 1),
        ];
        let cast = Fury::new(&talents).unwrap().avatar_cooldown().unwrap();
        assert_eq!((cast.duration_ms, cast.cooldown_ms), (20_000, 90_000));
        assert_eq!((cast.storm_charges, cast.storm_duration_ms), (2, 4000));
        assert_eq!(cast.blast_extension_ms, 2000);
        assert_eq!(cast.rage, Rage::default());
    }

    #[test]
    fn only_the_last_valid_berserker_tier_extends_recklessness_and_grants_stacks() {
        for (middle, last) in [(0, false), (1, false), (2, false), (2, true)] {
            let mut entries = vec![(112281, 1), (137004, 1)];
            if middle != 0 {
                entries.push((137003, middle));
            }
            if last {
                entries.push((137002, 1));
            }
            let fury = Fury::new(&entries).unwrap();
            let cast = fury.recklessness_cooldown().unwrap();
            assert_eq!(fury.berserker_rank().unwrap(), 1 + middle + u8::from(last));
            assert_eq!(cast.cooldown_ms, 90000);
            assert_eq!(
                (cast.duration_ms, cast.berserk_stacks),
                if last { (18000, 3) } else { (12000, 0) }
            );
        }
        for entries in [
            vec![(112281, 1), (137003, 1)],
            vec![(112281, 1), (137004, 1), (137003, 1), (137002, 1)],
        ] {
            let fury = Fury::new(&entries).unwrap();
            assert_eq!(fury.recklessness_cooldown(), Err(Error::Entry));
        }
    }

    #[test]
    fn require_the_selected_button_and_reject_unmodeled_effects() {
        let empty = Fury::new(&[]).unwrap();
        assert_eq!(empty.avatar_cooldown(), Err(Error::Entry));
        assert_eq!(empty.recklessness_cooldown(), Err(Error::Entry));
        for id in [134032, 118833, 137002] {
            let fury = Fury::new(&[(112281, 1), (id, 1)]).unwrap();
            assert_eq!(fury.recklessness_cooldown(), Err(Error::Entry));
        }
        for id in [134032, 117402, 136068] {
            let fury = Fury::new(&[(112285, 1), (id, 1)]).unwrap();
            assert_eq!(fury.avatar_cooldown(), Err(Error::Entry));
        }
    }
}
