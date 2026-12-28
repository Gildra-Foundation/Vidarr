//! Static controls shared with the independent verifier. No report inputs.
use retail_formulas::{
    armor::Armor,
    fury::{
        equipped::ItemStats,
        priority::Branch,
        rotation::{Grid, Resolution, StrikeBonuses, Target, ThaneBonuses},
        Fury,
    },
    stock::Weapon,
};

#[derive(Clone, Copy, PartialEq, Eq)]
enum Thunder {
    None,
    Blast,
    Snap,
    Flashing,
}

fn main() {
    let grid = match std::env::args().nth(1).as_deref() {
        Some("exact") => Grid::Exact,
        Some("thresholds") => Grid::Thresholds,
        Some("5") => Grid::Five,
        Some("2") => Grid::Two,
        None | Some("1") => Grid::One,
        _ => panic!("expected rage grid 1, 2, 5, thresholds or exact"),
    };
    let weapon = |min: f64, max: f64| Weapon {
        min,
        max,
        speed: 3.6,
        dps: (min + max) / 2. / 3.6,
    };
    let mut heroes = false;
    let mut execute = false;
    let mut sudden = false;
    let mut slayer_only = false;
    let mut demise = false;
    let mut cooldowns = false;
    let mut abandon = false;
    let mut berserker = false;
    let mut anger = false;
    let mut wounds = false;
    let mut strike_passives = false;
    let mut blood = false;
    let mut cold = false;
    let mut blast = false;
    let mut snap = false;
    let mut passives = false;
    let mut burst_passives = false;
    let mut surge = false;
    let mut capacitance = false;
    let mut storm = false;
    let mut storm_full = false;
    let mut storm_power = false;
    let mut power = false;
    let mut shared = false;
    let mut weapon_bins = 1u8;
    for arg in std::env::args().skip(2) {
        match arg.as_str() {
            "--heroes" => heroes = true,
            "--execute" => execute = true,
            "--sudden" => sudden = true,
            "--slayer-only" => slayer_only = true,
            "--demise" => demise = true,
            "--cooldowns" => cooldowns = true,
            "--abandon" => abandon = true,
            "--berserker" => berserker = true,
            "--anger" => anger = true,
            "--wounds" => wounds = true,
            "--strike-passives" => strike_passives = true,
            "--blood" => blood = true,
            "--cold" => cold = true,
            "--blast" => blast = true,
            "--snap" => snap = true,
            "--passives" => passives = true,
            "--burst-passives" => burst_passives = true,
            "--capacitance" => capacitance = true,
            "--surge" => surge = true,
            "--power" => power = true,
            "--storm-power" => storm_power = true,
            "--avatar-storm" => storm = true,
            "--avatar-storm-full" => storm_full = true,
            "--shared" => shared = true,
            other => weapon_bins = other
                .strip_prefix("--bins=")
                .expect(
                    "expected --heroes, --execute, --sudden, --slayer-only, --demise, --cooldowns, --abandon, --berserker, --anger, --wounds, --strike-passives, --blood, --cold, --blast, --snap, --passives, --burst-passives, --surge, --capacitance, --avatar-storm, --avatar-storm-full, --storm-power, --power, --shared or --bins=N",
                )
                .parse()
                .expect("invalid weapon bins"),
        }
    }
    assert!(
        !(abandon && cooldowns),
        "--abandon already enables the cooldowns"
    );
    assert!(
        !(storm && storm_full),
        "choose one Avatar of the Storm control"
    );
    storm |= storm_full;
    assert!(
        !(anger && berserker),
        "--anger includes all Berserker ranks"
    );
    berserker |= anger;
    if berserker {
        assert!(
            !(abandon || cooldowns || heroes || sudden || demise || slayer_only),
            "--berserker uses the Slayer Abandon controls"
        );
        slayer_only = true;
        abandon = true;
    }
    cooldowns |= abandon;
    let thane_series = [
        blast,
        snap,
        passives,
        burst_passives,
        surge,
        capacitance,
        storm,
        storm_power,
        power,
    ]
    .into_iter()
    .filter(|x| *x)
    .count();
    assert!(
        thane_series == 0
            || (thane_series == 1 && !(heroes || sudden || slayer_only || demise || cooldowns)),
        "choose one Thane series and optionally --execute and --bins=N"
    );
    assert!(
        !cooldowns || !(heroes || demise || (sudden && !slayer_only)),
        "cooldown controls exclude heroes and require --slayer-only for --sudden"
    );
    assert!(
        !shared || (snap || passives || burst_passives || strike_passives),
        "--shared requires --snap, --passives, --burst-passives or --strike-passives"
    );
    blast = thane_series > 0;
    surge |= capacitance;
    snap |= burst_passives || surge;
    passives |= burst_passives;
    abandon |= snap;
    storm_full |= storm_power;
    storm |= storm_power;
    cooldowns |= snap || storm;
    capacitance |= storm;
    surge |= storm;
    let power_header = if power || storm_power {
        ",burst_of_power,power_procs_per_s,power_consumed_per_s,power_wasted_per_s,power_expired_per_s,power_uptime,power_rage_per_s"
    } else {
        ""
    };
    let storm_header = if storm_full {
        ",avatar_of_the_storm,avatar_procs_per_s,improved_raging_blow,wrath_and_fury"
    } else if storm {
        ",avatar_of_the_storm,avatar_procs_per_s"
    } else {
        ""
    };
    heroes |= blast;
    let cap_header = if capacitance {
        ",capacitance,avatar_extensions_per_s"
    } else {
        ""
    };
    let surge_header = if surge {
        ",storm_surge,thunder_wait_rounding"
    } else {
        ""
    };
    let snap_header = if snap { ",snap_induction" } else { "" };
    let passives_header = if passives {
        ",strength_of_the_mountain,conductivity"
    } else {
        ""
    };
    let blast_header = if blast {
        ",thunder_blast,flashing_skies,blast_per_s,blast_dps,blast_uptime,blast_granted_per_s,blast_wasted_per_s,blast_expired_per_s,blast_lightning_per_s"
    } else {
        ""
    };
    let wound_header = if wounds {
        assert!(
            execute && !(sudden || heroes || demise || cooldowns || blast || slayer_only),
            "--wounds needs both plain --execute lists"
        );
        ",wounds_dps,wounds_ticks_per_s,wounds_uptime,wounds_effective_ticks_per_s"
    } else {
        ""
    };
    let anger_header = if anger {
        ",anger_reduction_per_s,anger_excess_per_s"
    } else {
        ""
    };
    let berserker_header = if berserker {
        ",berserker_rank,berserk_mean_stacks,berserk_uptime,berserk_granted_per_s,rampage_reck_per_s"
    } else {
        ""
    };
    let abandon_header = if abandon {
        ",bloodbath_per_s,crushing_blow_per_s,bloodbath_dps,crushing_blow_dps,activation_rage_per_s,activation_waste_per_s,bloodbath_dot_dps,bloodbath_ticks_per_s"
    } else {
        ""
    };
    assert!(
        !demise || (slayer_only && sudden && heroes),
        "--demise needs --slayer-only --heroes --sudden"
    );
    let cooldown_header = if cooldowns {
        ",recklessness,avatar,recklessness_per_s,avatar_per_s,recklessness_uptime,avatar_uptime,overlap"
    } else {
        ""
    };
    // Only the Thane single-target list contains Avatar (apl.tsv:85–86).
    let variants: &[_] = if power {
        &[("thane", Branch::Thane, false, false, Thunder::Flashing)]
    } else if storm {
        &[("thane", Branch::Thane, false, true, Thunder::Flashing)]
    } else if passives {
        &[(
            "thane",
            Branch::Thane,
            burst_passives,
            burst_passives,
            Thunder::Flashing,
        )]
    } else if surge {
        &[
            ("thane", Branch::Thane, true, true, Thunder::Snap),
            ("thane", Branch::Thane, true, true, Thunder::Flashing),
        ]
    } else if snap {
        &[
            ("thane", Branch::Thane, true, true, Thunder::Blast),
            ("thane", Branch::Thane, true, true, Thunder::Snap),
            ("thane", Branch::Thane, true, true, Thunder::Flashing),
        ]
    } else if blast {
        &[
            ("thane", Branch::Thane, false, false, Thunder::None),
            ("thane", Branch::Thane, false, false, Thunder::Blast),
            ("thane", Branch::Thane, false, false, Thunder::Flashing),
        ]
    } else if cooldowns {
        &[
            ("slayer", Branch::Slayer, true, false, Thunder::None),
            ("thane", Branch::Thane, true, false, Thunder::None),
            ("thane", Branch::Thane, false, true, Thunder::None),
            ("thane", Branch::Thane, true, true, Thunder::None),
        ]
    } else {
        &[
            ("slayer", Branch::Slayer, false, false, Thunder::None),
            ("thane", Branch::Thane, false, false, Thunder::None),
        ]
    };
    let tiers: &[&[u32]] = &[
        &[],
        &[137004],
        &[137004, 137003],
        &[137004, 137003, 137003],
        &[137004, 137003, 137003, 137002],
    ];
    let passives_header_extra = if cold {
        assert!(
            heroes
                && !(blood
                    || strike_passives
                    || sudden
                    || slayer_only
                    || wounds
                    || cooldowns
                    || blast
                    || demise
                    || shared),
            "--cold requires both --heroes lists and independent solutions"
        );
        ",cold_steel,bloodborne,gushing_dps,gushing_per_s,gushing_effective_ticks_per_s,gushing_uptime"
    } else if blood {
        assert!(
            heroes
                && !(strike_passives
                    || sudden
                    || slayer_only
                    || wounds
                    || cooldowns
                    || blast
                    || demise
                    || shared),
            "--blood requires both --heroes lists and independent solutions"
        );
        ",ragedrinker,scent_of_blood"
    } else if strike_passives {
        assert!(
            heroes && !(sudden || slayer_only || wounds || cooldowns || blast || demise),
            "--strike-passives requires both --heroes lists"
        );
        ",barbaric_training,crushing_force"
    } else {
        ""
    };
    let bonuses: &[&[u32]] = if cold {
        &[&[], &[112271], &[112270], &[112271, 112270]]
    } else if blood {
        &[&[], &[136447], &[136454], &[136447, 136454]]
    } else if strike_passives {
        &[&[], &[112209], &[134226], &[112209, 134226]]
    } else if berserker {
        &tiers[usize::from(!anger)..]
    } else if storm_power {
        &[&[117402], &[117402, 117404]]
    } else if power {
        &[&[], &[117404]]
    } else if storm {
        &[&[], &[117402]]
    } else if passives {
        &[&[], &[117405], &[136069], &[117405, 136069]]
    } else if capacitance {
        &[&[136070], &[136070, 136068]]
    } else if surge {
        &[&[], &[136070]]
    } else {
        &[&[]]
    };
    let demise_header = if demise {
        ",sd_rppm_per_s,demise_per_s"
    } else {
        ""
    };
    let bin_header = if weapon_bins == 1 { "" } else { ",weapon_bins" };
    let bin_value = if weapon_bins == 1 {
        String::new()
    } else {
        format!(",{weapon_bins}")
    };
    let entries = [
        (112182, 1),
        (112216, 1),
        (112261, 1),
        (112265, 1),
        (112259, 1),
        (112277, 1),
        (112268, 1),
        (112299, 2),
        (112255, 1),
        (112272, 1),
        (119112, 1),
    ];
    let extra = if execute || sudden {
        ",execute_phase,execute_per_s,execute_spend,execute_dps"
    } else {
        ""
    };
    let sd_header = if sudden {
        ",sd_per_s,sd_consumed_per_s,sd_uptime,sd_tries_per_s"
    } else {
        ""
    };
    let stacks_header = if (execute || sudden) && heroes && !blast {
        ",executioner_uptime,executioner_mean_stacks,executioner_at_execute,executioner_bonus_dps,executioner_overflow_bound"
    } else {
        ""
    };
    println!("profile,branch,dps,grid,states,links,residual,bt_per_s,rb_per_s,rampage_per_s,ww_per_s,enrage,idle,generated,refunded,spent,wasted,auto_dps,bt_dps,rb_dps,rampage_dps,ww_dps,heroes,tc_per_s,lightning_per_s,slayer_per_s,tc_dps,lightning_dps,slayer_dps{extra}{sd_header}{stacks_header}{bin_header}{demise_header}{cooldown_header}{abandon_header}{blast_header}{snap_header}{passives_header}{surge_header}{cap_header}{storm_header}{power_header}{berserker_header}{anger_header}{wound_header}{passives_header_extra}");
    for (profile, race, strength, ratings, main, off) in [
        (
            "low",
            "pandaren",
            1300.,
            [600., 1000., 1000., 100.],
            weapon(300., 420.),
            weapon(270., 378.),
        ),
        (
            "high",
            "dwarf",
            2100.,
            [1000., 1170., 1000., 260.],
            weapon(450., 630.),
            weapon(360., 504.),
        ),
    ] {
        let items = [ItemStats {
            strength,
            ratings,
            ..Default::default()
        }];
        // The profile, weapons, phase and resolution are fixed inside
        // this batch. The remaining key includes all feedback talents.
        let mut solutions = std::collections::BTreeMap::new();
        let mut strikes = std::collections::BTreeMap::new();
        for (&(name, branch, recklessness, avatar, thunder), &selected) in variants
            .iter()
            .flat_map(|v| bonuses.iter().map(move |b| (v, b)))
        {
            if (slayer_only && branch != Branch::Slayer) || (abandon && !recklessness) {
                continue;
            }
            let start = std::time::Instant::now();
            let mut active = entries.to_vec();
            // The two paired Storm series differ only by Improved Raging
            // Blow and Wrath and Fury. Both compare the same aura toggle.
            if storm && !storm_full {
                active.retain(|&(id, _)| id != 112259 && id != 112255);
            }
            let storm_surge = selected.contains(&136070);
            let mountain = selected.contains(&117405);
            let conductivity = selected.contains(&136069);
            if berserker {
                // Node 110412 stores the middle two points in one ranked entry.
                for run in selected.chunk_by(|a, b| a == b) {
                    active.push((run[0], run.len() as u8));
                }
            } else if !shared {
                active.extend(selected.iter().map(|&id| (id, 1)));
            }
            if wounds {
                active.push((136451, 1));
            }
            if anger {
                active.push((134032, 1));
            }
            let thunder_blast = thunder != Thunder::None;
            let flashing = thunder == Thunder::Flashing;
            if thunder == Thunder::Snap {
                active.push((118833, 1));
            }
            if thunder_blast {
                active.push((117382, 1));
            }
            if flashing && !shared {
                active.push((117394, 1));
            }
            if abandon {
                active.push((119139, 1));
            }
            if recklessness {
                active.push((112281, 1));
            }
            if avatar {
                active.push((112285, 1));
            }
            if sudden {
                active.push((112301, 1));
            }
            if heroes {
                match branch {
                    Branch::Slayer => active.push((117411, 1)),
                    Branch::Thane => active.extend_from_slice(&[
                        (112205, 1),
                        (117400, 1),
                        (117413, 1),
                        (117389, 1),
                    ]),
                }
            }
            if demise {
                active.push((117385, 1));
            }
            let target = Target {
                armor: Armor::RAID_90,
                health_pct: if execute { 15. } else { 100. },
            };
            let resolution = Resolution {
                rage: grid,
                weapon_bins,
            };
            let fresh =
                !shared || !(solutions.contains_key(&active) || strikes.contains_key(&active));
            let r = if shared && strike_passives {
                let solution = strikes.entry(active).or_insert_with_key(|build| {
                    Fury::new(build)
                        .unwrap()
                        .strike_damage(
                            branch,
                            race,
                            &items,
                            false,
                            [&main, &off],
                            target,
                            resolution,
                        )
                        .unwrap_or_else(|e| panic!("{profile}/{name}: {e:?}"))
                });
                solution.rates(StrikeBonuses {
                    barbaric_training: selected.contains(&112209),
                    crushing_force: selected.contains(&134226),
                })
            } else if shared {
                let solution = solutions.entry(active).or_insert_with_key(|build| {
                    Fury::new(build)
                        .unwrap()
                        .thane_damage(race, &items, false, [&main, &off], target, resolution)
                        .unwrap_or_else(|e| panic!("{profile}/{name}: {e:?}"))
                });
                solution.rates(ThaneBonuses {
                    strength_of_the_mountain: mountain,
                    conductivity,
                    flashing_skies: flashing,
                })
            } else {
                Fury::new(&active).unwrap().rotation(
                    branch,
                    race,
                    &items,
                    false,
                    [&main, &off],
                    target,
                    resolution,
                )
            }
            .unwrap_or_else(|e| panic!("{profile}/{name}: {e:?}"));
            eprintln!(
                "{profile} {name} {} {:.6} ms",
                if fresh { "solve" } else { "reuse" },
                start.elapsed().as_secs_f64() * 1000.
            );
            let passives_extra = if cold {
                format!(
                    ",{},{},{:.6},{:.10},{:.10},{:.10}",
                    u8::from(selected.contains(&112271)),
                    u8::from(selected.contains(&112270)),
                    r.gushing_dps,
                    r.gushing_per_second,
                    r.gushing_effective_ticks_per_second,
                    r.gushing_uptime
                )
            } else if blood {
                format!(
                    ",{},{}",
                    u8::from(selected.contains(&136447)),
                    u8::from(selected.contains(&136454))
                )
            } else if strike_passives {
                format!(
                    ",{},{}",
                    u8::from(selected.contains(&112209)),
                    u8::from(selected.contains(&134226))
                )
            } else {
                String::new()
            };
            let power_values = if power || storm_power {
                let p = &r.power;
                format!(
                    ",{},{:.12},{:.12},{:.12},{:.12},{:.12},{:.12}",
                    u8::from(selected.contains(&117404)),
                    p.procs_per_second,
                    p.consumed_per_second,
                    p.wasted_per_second,
                    p.expired_per_second,
                    p.uptime,
                    p.rage_per_second
                )
            } else {
                String::new()
            };
            let mut storm_values = if storm {
                format!(
                    ",{},{:.12}",
                    u8::from(selected.contains(&117402)),
                    r.avatar_procs_per_second
                )
            } else {
                String::new()
            };
            if storm_full {
                storm_values.push_str(",1,1");
            }
            let cap_values = if capacitance {
                format!(
                    ",{},{:.12}",
                    u8::from(selected.contains(&136068)),
                    r.avatar_extensions_per_second
                )
            } else {
                String::new()
            };
            let surge_values = if surge {
                format!(",{},{:.12}", u8::from(storm_surge), r.thunder_wait_rounding)
            } else {
                String::new()
            };
            let bonus_values = if passives {
                format!(",{},{}", u8::from(mountain), u8::from(conductivity))
            } else {
                String::new()
            };
            let snap_value = if !snap {
                ""
            } else if thunder == Thunder::Snap {
                ",1"
            } else {
                ",0"
            };
            let blast_values = if blast {
                format!(
                    ",{},{},{:.9},{:.9},{:.9},{:.9},{:.9},{:.9},{:.9}",
                    u8::from(thunder_blast),
                    u8::from(flashing),
                    r.blast_per_second,
                    r.blast_dps,
                    r.blast_uptime,
                    r.blast_granted_per_second,
                    r.blast_wasted_per_second,
                    r.blast_expired_per_second,
                    r.blast_lightning_per_second
                )
            } else {
                String::new()
            };
            let wound_values = if wounds {
                format!(
                    ",{:.8},{:.10},{:.10},{:.10}",
                    r.wounds_dps,
                    r.wounds_ticks_per_second,
                    r.wounds_uptime,
                    r.wounds_effective_ticks_per_second
                )
            } else {
                String::new()
            };
            let anger_values = if anger {
                format!(
                    ",{:.12},{:.12}",
                    r.anger_reduction_per_second, r.anger_excess_per_second
                )
            } else {
                String::new()
            };
            let berserker_values = if berserker {
                let b = r.berserker;
                format!(
                    ",{},{:.12},{:.12},{:.12},{:.12}",
                    selected.len(),
                    b.mean_stacks,
                    b.uptime,
                    b.granted_per_second,
                    b.rampage_reck_per_second
                )
            } else {
                String::new()
            };
            let abandon_values = if abandon {
                format!(
                    ",{:.9},{:.9},{:.9},{:.9},{:.9},{:.9},{:.9},{:.9}",
                    r.bloodbath_per_second,
                    r.crushing_blow_per_second,
                    r.bloodbath_dps,
                    r.crushing_blow_dps,
                    r.activation_rage_per_second,
                    r.activation_waste_per_second,
                    r.bloodbath_dot_dps,
                    r.bloodbath_ticks_per_second
                )
            } else {
                String::new()
            };
            let cooldown_values = if cooldowns {
                format!(
                    ",{},{},{:.9},{:.9},{:.9},{:.9},{:.9}",
                    u8::from(recklessness),
                    u8::from(avatar),
                    r.recklessness_per_second,
                    r.avatar_per_second,
                    r.recklessness_uptime,
                    r.avatar_uptime,
                    r.overlap
                )
            } else {
                String::new()
            };
            let demise_values = if demise {
                format!(
                    ",{:.9},{:.9}",
                    r.sudden_death_rppm_per_second, r.imminent_demise_per_second
                )
            } else {
                String::new()
            };
            let extra = if execute || sudden {
                format!(
                    ",{},{:.8},{:.8},{:.6}",
                    u8::from(execute),
                    r.execute_per_second,
                    r.execute_spend,
                    r.execute_dps
                )
            } else {
                String::new()
            };
            let sd = if sudden {
                format!(
                    ",{:.9},{:.9},{:.9},{:.9}",
                    r.sudden_death_per_second,
                    r.sudden_death_consumed_per_second,
                    r.sudden_death_uptime,
                    r.sudden_death_attempts_per_second
                )
            } else {
                String::new()
            };
            let stacks = if (execute || sudden) && heroes && !blast {
                let e = r.executioner.unwrap_or_default();
                format!(
                    ",{:.9},{:.9},{:.9},{:.6},{:.12}",
                    e.uptime, e.mean_stacks, e.at_execute, e.bonus_dps, e.overflow_bound
                )
            } else {
                String::new()
            };
            println!("{profile},{name},{:.6},{grid:?},{},{},{:.4e},{:.8},{:.8},{:.8},{:.8},{:.8},{:.8},{:.8},{:.8},{:.8},{:.8},{:.6},{:.6},{:.6},{:.6},{:.6},{},{:.8},{:.8},{:.8},{:.6},{:.6},{:.6}{extra}{sd}{stacks}{bin_value}{demise_values}{cooldown_values}{abandon_values}{blast_values}{snap_value}{bonus_values}{surge_values}{cap_values}{storm_values}{power_values}{berserker_values}{anger_values}{wound_values}{passives_extra}",
            r.dps,r.states,r.transitions,r.residual,r.bloodthirst_per_second,r.raging_blow_per_second,r.rampage_per_second,
            r.whirlwind_per_second,r.enrage_uptime,r.idle_fraction,r.generated,r.refunded,r.spent,r.wasted,
            r.weapon_dps,r.bloodthirst_dps,r.raging_blow_dps,r.rampage_dps,r.whirlwind_dps,u8::from(heroes),r.clap_per_second,r.lightning_per_second,r.slayer_per_second,r.clap_dps,r.lightning_dps,r.slayer_dps);
        }
    }
}
