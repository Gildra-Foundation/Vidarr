//! Fury's two instant, non-damaging cooldowns in Live 18428cd. Both
//! derive from warrior_spell_t, so neither attempts Sudden Death or
//! Slayer's Strike (sc_warrior.cpp:1630–1719). Neither sets use_off_gcd:
//! in the default APL, check readiness at the normal decision and repeat
//! selection with the new buff at the same time (player.cpp:4351,6984).
//! Single-target Slayer uses only Recklessness (line 47). Thane checks
//! Recklessness and then Avatar before the first attack (lines 85–87).
use super::{rage::Rage, Fury};
use crate::{spell, Cost, Error, Lifetime, Ms, Op, Stats, Value};

/// Fury uses effect #3 of 152278 for both Avatar and Recklessness.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct AngerManagement {
    rage_per_second: u16,
}

impl AngerManagement {
    /// Reduction for one actual cost, before refunds or subsequent grants.
    /// Apply to each running cooldown at the spend, discarding any excess
    /// (sc_warrior.cpp:1446-1455,1505-1516 and cooldown.cpp:254-277).
    pub fn reduction_us(self, spend: Rage) -> Result<u64, Error> {
        // timespan.hpp:74-76 casts (-rage / divisor) * 1000 to integer
        // milliseconds toward zero. Keep the two double operations in order
        // even at nominally integral boundaries such as 21.4 rage.
        let ms = (spend.points() / f64::from(self.rage_per_second) * 1000.) as u64;
        ms.checked_mul(1000).ok_or(Error::Overflow)
    }
}

/// One manual activation from an inactive aura, without item effects.
/// Both timers use wall time. Apply the uncapped grant before the new
/// aura. Subsequent damage and rage use the attack-specific formulas.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Cooldown {
    pub cooldown_ms: Ms,
    /// Subsequent spends shorten the remaining cooldown, never the aura.
    pub anger: Option<AngerManagement>,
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
    fn anger_management(&self) -> Result<Option<AngerManagement>, Error> {
        let Some(talent) = self.entry(134032) else {
            return Ok(None);
        };
        let timing = spell(152278).ok_or(Error::Entry)?.timing;
        if talent.talent().spell != 152278
            || talent.rank() != 1
            || timing.internal_ms.is_some()
            || timing.cooldown_ms.is_some()
        {
            return Err(Error::Entry);
        }
        // The extracted Dummy aura carries a raw divisor, not a percent.
        let divisor = talent
            .effects()
            .find(|e| e.effect.index == 3 && e.effect.id == 738451)
            .ok_or(Error::Entry)?
            .raw();
        if !(1. ..=f64::from(u16::MAX)).contains(&divisor) || divisor.fract() != 0. {
            return Err(Error::Entry);
        }
        Ok(Some(AngerManagement {
            rage_per_second: divisor as u16,
        }))
    }

    fn activation(&self, entry: u32, id: u32, energize: u16) -> Result<Cooldown, Error> {
        if self.entry(entry).ok_or(Error::Entry)?.talent().spell != id {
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
            anger: self.anger_management()?,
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
        // The fixed rotation requires the complete Clap/Blast pair.
        if self.entry(118833).is_some()
            && (self.entry(112205).is_none() || self.entry(117382).is_none())
        {
            return Err(Error::Entry);
        }
        self.variable_recklessness()
    }

    /// Snap grants the buff independently of the Bloodthirst proc talent.
    /// Availability of the consuming attack is checked by the rotation.
    pub(super) fn variable_recklessness(&self) -> Result<Cooldown, Error> {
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
            if self.entry(117400).is_none()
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

    // M70:1778–1791,1831–1836,7445,8356. The same buff spell
    // exists for a background proc even without the hard-cast talent.
    pub(super) fn avatar_buff(&self) -> Result<&'static crate::Spell, Error> {
        if self.entry(112285).is_none()
            && !(self.entry(117400).is_some() && self.entry(117402).is_some())
        {
            return Err(Error::Entry);
        }
        spell(107574).ok_or(Error::Entry)
    }

    pub(super) fn storm_duration_ms(&self) -> Result<Ms, Error> {
        let storm = self.entry(117402).ok_or(Error::Entry)?;
        let seconds = self.raw(117402, 3);
        if storm.talent().spell != 437134
            || self.entry(117400).is_none()
            || !(1. ..=f64::from(u32::MAX) / 3e6).contains(&seconds)
            || seconds.fract() != 0.
            || !(0. ..=100.).contains(&self.raw(117402, 2))
        {
            return Err(Error::Entry);
        }
        Ok(seconds as Ms * 1000)
    }

    /// sc_warrior.cpp:1810–1836,4044. Avatar of the Storm also grants
    /// Thunder Blast and resets Thunder Clap. Capacitance extends Avatar.
    pub fn avatar_cooldown(&self) -> Result<Cooldown, Error> {
        if (self.entry(117402).is_some() || self.entry(136068).is_some())
            && (self.entry(112205).is_none() || self.entry(117382).is_none())
        {
            return Err(Error::Entry);
        }
        self.variable_avatar()
    }

    /// The manual grant uses the same buff as Snap. An unavailable
    /// Thunder Clap prevents spending, not granting (M70:1825–1829,4069–4074).
    pub(super) fn variable_avatar(&self) -> Result<Cooldown, Error> {
        let mut cast = self.activation(112285, 107574, 2)?;
        if self.entry(117402).is_some() {
            // sc_warrior.cpp:1774–1791,1825–1835,2386–2389,7864–7866.
            // Fury disables effect #4. The proc reads the base seconds
            // of #3 and uses the same zero-resource spell as a hard cast.
            let charges = self.raw(117402, 1);
            let duration = self.storm_duration_ms()?;
            if cast.rage != Rage::default()
                || !(1. ..=u8::MAX as f64).contains(&charges)
                || charges.fract() != 0.
                || duration >= cast.duration_ms
            {
                return Err(Error::Entry);
            }
            cast.storm_charges = charges as u8;
            cast.storm_duration_ms = duration;
        }
        cast.blast_extension_ms = self.capacitance_ms()?;
        Ok(cast)
    }

    /// A Blast can extend either a manual or a background Avatar.
    pub(super) fn capacitance_ms(&self) -> Result<Ms, Error> {
        let Some(cap) = self.entry(136068) else {
            return Ok(0);
        };
        if cap.talent().spell != 1270724 || self.entry(117400).is_none() {
            return Err(Error::Entry);
        }
        let Some(Lifetime::Finite(duration_ms)) = self.avatar_buff()?.timing.duration else {
            return Err(Error::Entry);
        };
        let effect = cap
            .effects()
            .find(|e| e.effect.index == 1 && e.effect.op == Op::Seconds)
            .ok_or(Error::Entry)?;
        let ms = effect.raw();
        if !(1. ..duration_ms as f64).contains(&ms) || ms.fract() != 0. {
            return Err(Error::Entry);
        }
        Ok(ms as Ms)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn background_avatar_has_the_same_buff_without_a_manual_cooldown() {
        let triggered = Fury::new(&[(117400, 1), (117402, 1)]).unwrap();
        let manual = Fury::new(&[(112285, 1)]).unwrap();
        assert!(std::ptr::eq(
            triggered.avatar_buff().unwrap(),
            manual.avatar_buff().unwrap()
        ));
        assert_eq!(triggered.storm_duration_ms(), Ok(4000));
        assert_eq!(triggered.avatar_cooldown(), Err(Error::Entry));
        for id in [117400, 117402] {
            let orphan = Fury::new(&[(id, 1)]).unwrap();
            assert!(orphan.avatar_buff().is_err());
            assert!(orphan.storm_duration_ms().is_err());
        }
    }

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
                    anger: None,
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
    fn anger_management_keeps_base_timers_and_truncates_each_spend_to_milliseconds() {
        assert!(matches!(Fury::new(&[(134032, 2)]), Err(Error::Rank)));
        let fury = Fury::new(&[(112281, 1), (112285, 1), (134032, 1)]).unwrap();
        let reck = fury.recklessness_cooldown().unwrap();
        let avatar = fury.avatar_cooldown().unwrap();
        assert_eq!((reck.cooldown_ms, reck.duration_ms), (90_000, 12_000));
        assert_eq!((avatar.cooldown_ms, avatar.duration_ms), (90_000, 20_000));
        assert_eq!(reck.anger, avatar.anger);
        let anger = reck.anger.unwrap();
        assert_eq!(anger.rage_per_second, 20);
        let reduce = |points| {
            anger
                .reduction_us(Rage::from_points(points).unwrap())
                .unwrap()
        };
        assert_eq!(reduce(0.), 0);
        assert_eq!(reduce(20.), 1_000_000);
        assert_eq!(reduce(20.05), 1_002_000);
        assert_eq!(reduce(21.4), 1_069_000);
        assert_eq!(reduce(20.05) + reduce(20.05), 2_004_000);
    }

    #[test]
    fn anger_management_uses_execute_cost_before_the_grant() {
        use crate::{critical::CriticalDamage, fury::execute::ExecuteState};
        for improved in [false, true] {
            let mut talents = vec![(112281, 1), (134032, 1), (136453, 1)];
            if improved {
                talents.push((112300, 1));
            }
            let fury = Fury::new(&talents).unwrap();
            let anger = fury.recklessness_cooldown().unwrap().anger.unwrap();
            let cast = fury
                .execute(
                    &fury.precombat("dwarf", &[], false).unwrap(),
                    [90.; 2],
                    CriticalDamage::default(),
                    ExecuteState::default(),
                )
                .unwrap();
            assert_eq!(cast.rage.points(), if improved { 25. } else { 5. });
            for (rage, reduction) in [(20., 1_000_000), (32.95, 1_647_000), (80., 2_000_000)] {
                let spent = cast.cost(Rage::from_points(rage).unwrap()).unwrap();
                assert_eq!(
                    anger.reduction_us(spent).unwrap(),
                    if improved { 0 } else { reduction }
                );
            }
        }
    }

    #[test]
    fn anger_management_uses_discounted_rampage_cost_before_frothing_refund() {
        use crate::{critical::CriticalDamage, fury::rampage::RampageState};
        for (rank, reduction) in [(1, 3_250_000), (2, 2_500_000)] {
            let fury = Fury::new(&[
                (112277, 1),
                (112216, 1),
                (112281, 1),
                (137004, 1),
                (137003, rank),
                (134032, 1),
            ])
            .unwrap();
            let anger = fury.recklessness_cooldown().unwrap().anger.unwrap();
            let (stats, raw) = fury.precombat_with_berserk("dwarf", &[], false, 0).unwrap();
            for recklessness in [false, true] {
                let cast = fury
                    .rampage(
                        &stats,
                        [90.; 2],
                        CriticalDamage::default(),
                        RampageState {
                            recklessness,
                            strength_before_floor: Some(raw),
                            ..Default::default()
                        },
                    )
                    .unwrap();
                assert_eq!(cast.refund, cast.cost * 0.1);
                let spent = Rage::from_points(cast.cost).unwrap();
                assert_eq!(
                    anger.reduction_us(spent).unwrap(),
                    if recklessness { reduction } else { 4_000_000 }
                );
            }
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
    fn snap_and_manual_avatar_grants_do_not_require_the_bloodthirst_proc_or_clap() {
        let mut entries = vec![
            (112281, 1),
            (112285, 1),
            (119139, 1),
            (117400, 1),
            (117402, 1),
            (118833, 1),
            (136068, 1),
            (134032, 1),
        ];
        for extra in [None, Some(112205), Some(117382)] {
            if let Some(id) = extra {
                entries.push((id, 1));
            }
            let b = Fury::new(&entries).unwrap();
            let reck = b.variable_recklessness().unwrap();
            let avatar = b.variable_avatar().unwrap();
            assert!(reck.snap_induction);
            assert_eq!(reck.rage.points(), 50.);
            assert_eq!(avatar.storm_charges, 2);
            assert_eq!(avatar.blast_extension_ms, 2000);
            assert_eq!(avatar.anger, reck.anger);
            assert!(reck.anger.is_some());
            if extra == Some(117382) {
                assert_eq!(b.recklessness_cooldown(), Ok(reck));
                assert_eq!(b.avatar_cooldown(), Ok(avatar));
            } else {
                assert_eq!(b.recklessness_cooldown(), Err(Error::Entry));
                assert_eq!(b.avatar_cooldown(), Err(Error::Entry));
            }
        }
    }

    #[test]
    fn capacitance_reads_the_background_aura_without_a_manual_cast() {
        let mut entries = vec![(117400, 1), (117402, 1)];
        assert_eq!(Fury::new(&entries).unwrap().capacitance_ms(), Ok(0));
        entries.push((136068, 1));
        let b = Fury::new(&entries).unwrap();
        assert_eq!(b.capacitance_ms(), Ok(2000));
        assert_eq!(b.variable_avatar(), Err(Error::Entry));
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
        for id in [118833, 137002] {
            let fury = Fury::new(&[(112281, 1), (id, 1)]).unwrap();
            assert_eq!(fury.recklessness_cooldown(), Err(Error::Entry));
        }
        for id in [117402, 136068] {
            let fury = Fury::new(&[(112285, 1), (id, 1)]).unwrap();
            assert_eq!(fury.avatar_cooldown(), Err(Error::Entry));
        }
    }
}
