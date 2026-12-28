//! Cold Steel, Hot Blood on one target (M70 sc_warrior.cpp:2548–2555,
//! 2678–2688,2914–2929). The same Bloodthirst/Bloodbath crit as Deft
//! Experience applies Gushing Wound and, if the common ICD is ready,
//! grants rage. The ICD gates only the grant. Keep that branch distinct
//! until the rage cap, bleed refresh and Enrage have all been evaluated.

use super::{bloodbath::Bleed, equipped::Precombat, rage::Rage, Fury};
use crate::{spell, Error, Lifetime, Ms, Op, Spell, Stats, Value};

const WOUND: u32 = 385042;

#[derive(Clone, Copy, Debug, PartialEq)]
pub(super) struct ColdSteel {
    /// Gross conditional grant before resource overflow.
    pub rage: Rage,
    pub icd_ms: Ms,
    /// Full tick in the current stat window. Bloodborne is included.
    pub bleed: Bleed,
}

impl Fury {
    /// Both talent drivers use a guaranteed first-effect link on Live.
    fn cold_steel_link(
        &self,
        entry: u32,
        parent: u32,
        child: u32,
    ) -> Result<(&'static Spell, &'static Spell), Error> {
        let talent = self.entry(entry).ok_or(Error::Entry)?;
        let driver = spell(talent.talent().spell).ok_or(Error::Entry)?;
        if driver.id != parent
            || driver.proc_percent.unwrap_or(0) < 100
            || !talent.effects().any(|e| {
                e.effect.index == 1 && e.effect.op == Op::ProcLink && e.effect.trigger == child
            })
        {
            return Err(Error::Entry);
        }
        Ok((driver, spell(child).ok_or(Error::Entry)?))
    }

    /// Bloodborne is refreshed on every eligible parent, even on a
    /// non-crit (sc_warrior.cpp:2755–2756,2996–2997,8483–8484). Its
    /// 8 s always cover the 6 s bleed plus up to 1.8 s of carry.
    fn gushing_bloodborne(&self, duration_us: u64) -> Result<f64, Error> {
        if self.entry(112270).is_none() {
            return Ok(1.);
        }
        let (driver, aura) = self.cold_steel_link(112270, 385703, 1265406)?;
        let Some(Lifetime::Finite(ms)) = aura.timing.duration else {
            return Err(Error::Entry);
        };
        let maximum = duration_us.checked_mul(13).ok_or(Error::Overflow)? / 10;
        if ms.checked_mul(1000).ok_or(Error::Overflow)? <= maximum
            || aura.max_stacks.unwrap_or(1) != 1
            || aura.proc_percent.is_some_and(|p| p < 100)
            || [driver, aura]
                .iter()
                .any(|s| s.timing.internal_ms.unwrap_or(0) != 0)
        {
            return Err(Error::Entry);
        }
        let wound = spell(WOUND).ok_or(Error::Entry)?;
        aura.effects()
            .find_map(|e| e.amount_factor(wound, true))
            .ok_or(Error::Entry)
    }

    /// Resolve once per stat window. Unlike Bloodbath's extension and
    /// Deep Wounds' rolling weight, Gushing Wound uses pandemic refresh
    /// with preserved phase and a fractional final tick. Spell 385042
    /// has flag 436, no initial tick and no snapshot on effect 1018044
    /// (sc_spell_data.inc:19000,61648, action.cpp:669–685,2802–2811,4603).
    pub(super) fn cold_steel(
        &self,
        race: &str,
        stats: &Precombat,
        dps: [f64; 2],
        recklessness: bool,
        avatar: bool,
    ) -> Result<ColdSteel, Error> {
        // M70:2575,2806,7977–7978,9362–9377. The ICD belongs to
        // the talent, while the power units belong to its child spell.
        let (driver, grant) = self.cold_steel_link(112271, 383959, 383978)?;
        let icd_ms = driver.timing.internal_ms.ok_or(Error::Entry)?;
        let effect = grant
            .effects()
            .find(|e| {
                e.effect.index == 1 && e.effect.op == Op::Resource && e.effect.resource == "rage"
            })
            .ok_or(Error::Entry)?;
        let Value::Number(Op::Resource, points) = effect.evaluate(Stats::default())? else {
            return Err(Error::Entry);
        };
        let rage = Rage::from_points(points * self.rage_rules(recklessness)?.generator_factor)?;
        let mut bleed =
            self.periodic_bleed((WOUND, 1018044), race, stats, dps, recklessness, avatar)?;
        let factor = self.gushing_bloodborne(bleed.duration_us)?;
        bleed.damage = bleed.damage.map(|x| x * factor);
        if bleed.damage.iter().any(|x| !x.is_finite()) {
            return Err(Error::Overflow);
        }
        Ok(ColdSteel {
            rage,
            icd_ms,
            bleed,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn close(got: f64, expected: f64) {
        assert!(
            (got - expected).abs() <= 1e-12 * expected,
            "{got} vs {expected}"
        );
    }

    #[test]
    fn separate_critical_grant_is_amplified_before_capping() {
        let f = Fury::new(&[(112271, 1), (112281, 1)]).unwrap();
        let stats = f.precombat("pandaren", &[], false).unwrap();
        for (reck, gain) in [(false, 4.), (true, 6.)] {
            let t = f
                .cold_steel("pandaren", &stats, [100.; 2], reck, false)
                .unwrap();
            assert_eq!(t.icd_ms, 500);
            assert_eq!(t.rage.points(), gain);
            let result = f
                .rage_rules(reck)
                .unwrap()
                .balance(Rage::from_points(98.).unwrap(), Rage::default(), t.rage)
                .unwrap()
                .unwrap();
            assert_eq!(result.remaining.points(), 100.);
            assert_eq!(result.wasted.points(), gain - 2.);
        }
    }

    #[test]
    fn three_unhasted_tick_weights_use_main_hand_and_tick_time_stats() {
        let f = Fury::new(&[
            (112271, 1),
            (112281, 1),
            (112285, 1),
            (112240, 2),
            (119112, 1),
            (112266, 2),
            (112292, 2),
            (136448, 1),
        ])
        .unwrap();
        let mut stats = f.precombat("dwarf", &[], false).unwrap();
        stats.strength = 1000.;
        stats.crit = 0.25;
        stats.mastery_points = 10.;
        stats.damage_versatility = 0.08;
        for reck in [false, true] {
            for avatar in [false, true] {
                stats.attack_haste = 1.;
                let t = f
                    .cold_steel("dwarf", &stats, [100.15, 90.], reck, avatar)
                    .unwrap();
                stats.attack_haste = 0.7;
                assert_eq!(
                    t,
                    f.cold_steel("dwarf", &stats, [100.15, 205.], reck, avatar)
                        .unwrap()
                );
                assert_eq!(
                    (t.bleed.duration_us, t.bleed.period_us),
                    (6_000_000, 2_000_000)
                );
                let base = 1600. * 0.405 * 1.22 * 1.06 * 1.08;
                let chance = if reck { 0.45 } else { 0.25 };
                let normal = base * (1. + chance * 1.04) * if avatar { 1.20 } else { 1. };
                close(t.bleed.damage[0], normal);
                close(t.bleed.damage[1], normal * 1.35);
            }
        }
    }

    #[test]
    fn bloodborne_covers_even_the_last_partial_tick_once() {
        let f = Fury::new(&[(112271, 1)]).unwrap();
        let both = Fury::new(&[(112271, 1), (112270, 1)]).unwrap();
        let stats = f.precombat("pandaren", &[], false).unwrap();
        let resolve = |f: &Fury| {
            f.cold_steel("pandaren", &stats, [100.; 2], false, false)
                .unwrap()
        };
        let a = resolve(&f);
        let b = resolve(&both);
        assert_eq!(a.rage, b.rage);
        for k in 0..2 {
            close(b.bleed.damage[k], 1.2 * a.bleed.damage[k]);
        }
        // A longer base duration would need a separate tick-time check.
        assert_eq!(both.gushing_bloodborne(6_200_000), Err(Error::Entry));
    }

    #[test]
    fn missing_driver_or_manual_buff_is_rejected() {
        let f = Fury::new(&[(112271, 1)]).unwrap();
        let missing = Fury::new(&[(112270, 1)]).unwrap();
        let stats = f.precombat("pandaren", &[], false).unwrap();
        for (build, reck, avatar) in [
            (&missing, false, false),
            (&f, true, false),
            (&f, false, true),
        ] {
            assert_eq!(
                build.cold_steel("pandaren", &stats, [100.; 2], reck, avatar),
                Err(Error::Entry)
            );
        }
    }
}
