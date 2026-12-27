//! Stationary Human probe, no items beyond weapons, no potions,
//! interrupts, external buffs or racial actives. Compile the pull once.
use super::{spell, CombatStats, Op, Stats, Value};
use crate::Error;
use std::sync::LazyLock;

pub(super) struct Charge {
    pub approach: Option<f64>,
    pub speed: super::contact::Movement,
    pub uses: retail_combat::charges::Pool,
    pub damage: f64,
    pub rage: f64,
}

pub(super) fn stance() -> Result<f64, Error> {
    static ENABLED: LazyLock<bool> = LazyLock::new(|| {
        include_str!("../../../apl.tsv").lines().any(|row| {
            row.starts_with("72\t") && row.ends_with("\tprecombat\t+=\tberserker_stance\ttoggle=on")
        })
    });
    if !*ENABLED {
        return Err(Error::Entry);
    }
    Ok(1. + super::super::super::raw(386196, 1) / 100.)
}

impl Charge {
    pub fn prepare(
        stats: CombatStats,
        direct: f64,
        build: &super::super::Fury,
    ) -> Result<Self, Error> {
        static PULL: LazyLock<Result<(), Error>> = LazyLock::new(validate_pull);
        PULL.as_ref().map_err(|_| Error::Entry)?;
        // sc_warrior.cpp charge_impact uses the AP coefficient from
        // 126664 on spell 100, without the Fury damage aura on 126664.
        let impact = spell(126664).ok_or(Error::Entry)?;
        let Value::Number(Op::Damage, base) = impact
            .effects()
            .next()
            .ok_or(Error::Entry)?
            .evaluate(Stats {
                effective_ap: stats.main_ap,
                ..Stats::default()
            })?
        else {
            return Err(Error::Entry);
        };
        let energy = &spell(100).ok_or(Error::Entry)?.effects[1];
        if energy.resource != "rage" {
            return Err(Error::Entry);
        }
        let pool = spell(100)
            .ok_or(Error::Entry)?
            .timing
            .charges
            .ok_or(Error::Entry)?;
        let uses = retail_combat::charges::Pool::new(
            pool.count + build.raw(112249, 1) as u16,
            (pool.recharge_ms as f64 + build.raw(112249, 2)) as u64,
        )
        .map_err(|_| Error::Entry)?;
        Ok(Self {
            uses,
            approach: None,
            speed: super::contact::Movement::prepare(build),
            damage: base * direct * stats.critical.expected(stats.crit),
            rage: energy.value / energy.divisor,
        })
    }
}

fn validate_pull() -> Result<(), Error> {
    // Only this profile has no other available action before Slayer.
    // Fail closed on new default actions or a changed dispatch guard.
    let mut lines = include_str!("../../../apl.tsv").lines().filter_map(|s| {
        let mut f = s.split('\t');
        if f.next() != Some("72") {
            return None;
        }
        f.next()?;
        if f.next() != Some("default") {
            return None;
        }
        f.next()?;
        Some((f.next()?, f.next()?))
    });
    if lines.next() != Some(("auto_attack", "-")) {
        return Err(Error::Entry);
    }
    let Some(("charge", opts)) = lines.next() else {
        return Err(Error::Entry);
    };
    let mut dispatched = false;
    for (action, options) in lines {
        match (action, options) {
            ("run_action_list", "name=slayer,if=talent.slayers_dominance&active_enemies=1") => {
                dispatched = true;
                break;
            }
            ("call_action_list", "name=trinkets" | "name=variables") => (),
            (
                "heroic_leap"
                | "potion"
                | "pummel"
                | "lights_judgment"
                | "bag_of_tricks"
                | "berserking"
                | "blood_fury"
                | "fireblood"
                | "ancestral_call"
                | "invoke_external_buff",
                _,
            ) => (),
            _ => return Err(Error::Entry),
        }
    }
    let pull = crate::apl::Policy::from_rows(
        [("default", "=", "charge", opts)],
        "default",
        |_, key| ["time", "movement.distance"].iter().position(|&s| s == key),
        |name, opts| (name == "charge" && opts.is_empty()).then_some(()),
    )
    .map_err(|_| Error::Entry)?;
    if opts != "if=time<=0.5|movement.distance>5"
        || !dispatched
        || pull
            .choose(&mut [0., 0.], |_| true)
            .map_err(|_| Error::Entry)?
            .is_none()
    {
        return Err(Error::Entry);
    }
    Ok(())
}
