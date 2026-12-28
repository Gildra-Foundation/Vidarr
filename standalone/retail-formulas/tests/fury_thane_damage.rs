//! A second solve uses the real talents in the ordinary rotation, without
//! deriving any of its rewards from the reusable solution.
use retail_formulas::{
    armor::Armor,
    fury::{
        analytical::Failure,
        equipped::ItemStats,
        priority::Branch,
        rotation::{Grid, RotationRates, Target, ThaneBonuses, ThaneDamage},
        Fury,
    },
    stock::Weapon,
    Error,
};

const BASE: &[u32] = &[112261, 112265, 112277, 112205, 117400, 117382, 117413];
const PASSIVES: [&[u32]; 4] = [&[], &[117405], &[136069], &[117405, 136069]];
const WEAPONS: [&Weapon; 2] = [
    &Weapon {
        min: 300.,
        max: 420.,
        speed: 3.6,
        dps: 100.,
    },
    &Weapon {
        min: 270.,
        max: 378.,
        speed: 3.6,
        dps: 90.,
    },
];

struct Case {
    talents: Vec<u32>,
    race: &'static str,
    items: [ItemStats; 1],
    target: Target,
}

impl Case {
    fn new(extra: &[u32]) -> Self {
        Self {
            talents: [BASE, extra].concat(),
            race: "pandaren",
            items: [ItemStats {
                strength: 1300.,
                ratings: [600., 1000., 1000., 100.],
                ..Default::default()
            }],
            target: Armor::RAID_90.into(),
        }
    }

    fn build(&self, additions: &[u32]) -> Fury {
        let entries: Vec<_> = self
            .talents
            .iter()
            .chain(additions)
            .map(|&id| (id, 1))
            .collect();
        Fury::new(&entries).unwrap()
    }

    fn prepare(&self) -> Result<ThaneDamage, Failure> {
        self.build(&[]).thane_damage(
            self.race,
            &self.items,
            true,
            WEAPONS,
            self.target,
            Grid::Five,
        )
    }

    fn full(&self, additions: &[u32]) -> RotationRates {
        self.build(additions)
            .rotation(
                Branch::Thane,
                self.race,
                &self.items,
                true,
                WEAPONS,
                self.target,
                Grid::Five,
            )
            .unwrap()
    }

    fn compare(&self, solution: &ThaneDamage, additions: &[u32]) -> RotationRates {
        let rates = solution.rates(bonuses(additions)).unwrap();
        compare_all(&rates, self.full(additions), additions);
        rates
    }
}

fn bonuses(ids: &[u32]) -> ThaneBonuses {
    ThaneBonuses {
        strength_of_the_mountain: ids.contains(&117405),
        conductivity: ids.contains(&136069),
        flashing_skies: ids.contains(&117394),
    }
}

fn compare_all(actual: &RotationRates, full: RotationRates, additions: &[u32]) {
    // Exhaustive destructuring makes every new output require a comparison.
    macro_rules! fields {
        ($($field:ident),+ $(,)?) => {
            let RotationRates { states, transitions, executioner, residual, power, berserker, $($field,)+ } = full;
            assert_eq!(actual.states, states);
            assert_eq!(actual.transitions, transitions);
            assert!(actual.executioner.is_none() && executioner.is_none());
            assert_eq!(actual.residual, residual);
            assert_eq!(actual.power, power);
            assert_eq!(actual.berserker, berserker);
            $(
                assert!(
                    (actual.$field - $field).abs() <= 1e-12 * $field.abs().max(1.),
                    "{additions:?} {}: reused {:?}, full {:?}",
                    stringify!($field), actual.$field, $field,
                );
            )+
        };
    }
    fields!(
        dps,
        recklessness_per_second,
        avatar_per_second,
        avatar_procs_per_second,
        avatar_extensions_per_second,
        recklessness_uptime,
        avatar_uptime,
        overlap,
        activation_rage_per_second,
        activation_waste_per_second,
        bloodbath_dps,
        bloodbath_per_second,
        crushing_blow_dps,
        crushing_blow_per_second,
        anger_reduction_per_second,
        anger_excess_per_second,
        bloodbath_dot_dps,
        bloodbath_ticks_per_second,
        sudden_death_per_second,
        sudden_death_rppm_per_second,
        imminent_demise_per_second,
        sudden_death_consumed_per_second,
        sudden_death_uptime,
        sudden_death_attempts_per_second,
        execute_dps,
        execute_per_second,
        execute_spend,
        rend_dps,
        rend_uptime,
        rend_applications_per_second,
        rend_effective_ticks_per_second,
        gushing_dps,
        gushing_uptime,
        gushing_per_second,
        gushing_effective_ticks_per_second,
        wounds_dps,
        wounds_ticks_per_second,
        wounds_effective_ticks_per_second,
        wounds_uptime,
        slayer_dps,
        slayer_per_second,
        weapon_dps,
        bloodthirst_dps,
        raging_blow_dps,
        rampage_dps,
        whirlwind_dps,
        odyn_dps,
        odyn_dot_dps,
        odyn_per_second,
        odyn_ticks_per_second,
        odyn_rage_per_second,
        blast_dps,
        blast_per_second,
        blast_uptime,
        blast_granted_per_second,
        blast_wasted_per_second,
        blast_expired_per_second,
        blast_lightning_per_second,
        clap_dps,
        lightning_dps,
        clap_per_second,
        thunder_wait_rounding,
        lightning_per_second,
        bloodthirst_per_second,
        raging_blow_per_second,
        rampage_per_second,
        whirlwind_per_second,
        enrage_uptime,
        idle_fraction,
        generated,
        spent,
        refunded,
        wasted,
    );
}

#[test]
#[cfg_attr(
    debug_assertions,
    ignore = "rolling bleed distribution for release builds"
)]
fn deep_wounds_survives_reuse_of_the_thane_damage_solution() {
    let mut case = Case::new(&[136451]);
    case.target.health_pct = 15.;
    let solution = case.prepare().unwrap();
    let base = solution.rates(ThaneBonuses::default()).unwrap();
    let all = case.compare(&solution, &[117405, 136069, 117394]);
    assert!(all.wounds_dps > 0. && all.wounds_uptime > 0.);
    assert!((all.wounds_effective_ticks_per_second - 6. * all.execute_per_second).abs() < 1e-7);
    assert!((all.wounds_uptime - all.wounds_ticks_per_second).abs() < 1e-7);
    assert_eq!(all.wounds_dps, base.wounds_dps);
    assert!(all.lightning_dps > base.lightning_dps);
}

#[test]
fn base_requires_blast_and_excludes_all_preselected_bonuses() {
    for missing in [112205, 117400, 117382] {
        let mut case = Case::new(&[]);
        case.talents.retain(|&id| id != missing);
        assert_eq!(
            case.prepare().unwrap_err(),
            Failure::Formula(Error::Entry),
            "missing {missing}"
        );
    }
    for id in [117405, 136069, 117394] {
        assert_eq!(
            Case::new(&[id]).prepare().unwrap_err(),
            Failure::Formula(Error::Entry),
            "selected {id}"
        );
    }
    // Snap Induction without Recklessness must also fail the usual rotation guard.
    assert_eq!(
        Case::new(&[118833]).prepare().unwrap_err(),
        Failure::UnsupportedTalent(118833)
    );
}

#[test]
fn dwarf_execute_matches_all_eight_independent_solutions() {
    let mut case = Case::new(&[117389, 112259, 112255, 112268]);
    case.race = "dwarf";
    case.target.health_pct = 15.;
    case.items[0].ratings = [1000., 1170., 1000., 260.];
    let solution = case.prepare().unwrap();
    for passives in PASSIVES {
        let plain = case.compare(&solution, passives);
        let flashing = case.compare(&solution, &[passives, &[117394]].concat());
        assert!(plain.execute_per_second > 0. && plain.blast_per_second > 0.);
        assert!(plain.rampage_dps > 0. && plain.bloodthirst_dps > 0.);
        let extra = flashing.lightning_per_second - plain.lightning_per_second;
        assert!((extra - plain.blast_per_second).abs() < 1e-12);
        assert_eq!(plain.generated, flashing.generated);
    }
}

#[test]
fn thorims_might_preserves_passive_reuse_but_extra_bolts_change_rage() {
    let case = Case::new(&[118834]);
    let solution = case.prepare().unwrap();
    for passives in PASSIVES {
        assert_eq!(
            solution
                .rates(bonuses(&[passives, &[117394]].concat()))
                .unwrap_err(),
            Failure::UnsupportedTalent(117394)
        );
        case.compare(&solution, passives);
    }
    // This is a legal build in the full solver. Lightning gives rage and
    // changes the transition law, so a damage-only update would be wrong.
    let base = solution.rates(ThaneBonuses::default()).unwrap();
    let flashing = case.full(&[117394]);
    assert!(flashing.generated > base.generated);
    assert_ne!(flashing.rampage_per_second, base.rampage_per_second);
}

#[test]
#[cfg_attr(
    debug_assertions,
    ignore = "periodic Markov products for release builds"
)]
fn snap_excludes_flashing_but_allows_passives_during_reckless_abandon() {
    let case = Case::new(&[117389, 112281, 118833, 119139]);
    let solution = case.prepare().unwrap();
    assert_eq!(
        solution.rates(bonuses(&[117394])).unwrap_err(),
        Failure::UnsupportedTalent(117394)
    );
    let both = case.compare(&solution, &[117405, 136069]);
    assert!(both.recklessness_uptime > 0. && both.recklessness_uptime < 1.);
    assert!(both.bloodbath_dps > 0. && both.bloodbath_dot_dps > 0.);
    assert!(both.lightning_dps > 0.);
}

#[test]
#[cfg_attr(
    debug_assertions,
    ignore = "conditional Avatar products for release builds"
)]
fn damage_only_variants_keep_the_extended_avatar_distribution() {
    // At 0% haste the extension and the nominal deadline are exact
    // multiples of the time grid. Flashing Skies adds a bolt, never a
    // second refresh. Neither damage passive changes this conditional law.
    let mut case = Case::new(&[112285, 136070, 136068, 117389]);
    case.items[0].ratings[1] = 0.;
    let solution = case.prepare().unwrap();
    let base = solution.rates(ThaneBonuses::default()).unwrap();
    let all = case.compare(&solution, &[117394, 117405, 136069]);
    assert!(all.avatar_extensions_per_second > 0.);
    assert_eq!(
        all.avatar_extensions_per_second,
        base.avatar_extensions_per_second
    );
    assert_eq!(all.avatar_uptime, base.avatar_uptime);
    assert!(
        (all.lightning_per_second - base.lightning_per_second - base.blast_per_second).abs()
            < 1e-12
    );
    assert!(all.lightning_dps > base.lightning_dps);
    assert!(all.bloodthirst_dps > base.bloodthirst_dps);
}

#[test]
#[cfg_attr(
    debug_assertions,
    ignore = "joint Storm and Thunder balances for release builds"
)]
fn storm_preserves_damage_reuse_but_flashing_changes_the_law() {
    let mut case = Case::new(&[112285, 117402, 136070]);
    case.items[0].ratings = [0.; 4];
    let solution = case.prepare().unwrap();
    let r = case.compare(&solution, &[136069, 117405]);
    assert!(r.avatar_procs_per_second > 0.);
    assert!(matches!(
        solution.rates(bonuses(&[117394])),
        Err(Failure::UnsupportedTalent(117394))
    ));
}

#[test]
#[cfg_attr(
    debug_assertions,
    ignore = "joint Burst of Power distribution for release builds"
)]
fn power_keeps_damage_reuse_but_flashing_requires_its_own_solution() {
    let case = Case::new(&[117404]);
    let solution = case.prepare().unwrap();
    let passive = case.compare(&solution, &[136069, 117405]);
    assert!(passive.power.consumed_per_second > 0.);
    assert!(matches!(
        solution.rates(bonuses(&[117394])),
        Err(Failure::UnsupportedTalent(117394))
    ));
    let flashing = case.full(&[136069, 117405, 117394]);
    assert!(flashing.power.procs_per_second > passive.power.procs_per_second);
    assert!(flashing.bloodthirst_per_second > passive.bloodthirst_per_second);
}
