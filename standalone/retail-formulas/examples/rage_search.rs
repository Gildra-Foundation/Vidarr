//! Level 90 controls. --talents keeps the Human weapon probe.
//! --profile-stats imports race and talents, taking two extra columns for
//! nonweapon strength and base armor. --plate-stats also takes eight plate IDs.
//! --plate-effects appends the checked Arcanoweave and Voidclaw levels (0 if absent).
//! --gear-effects adds the two ring enchantment IDs (0 if absent).
//! The importer must reject all other item effects.
use retail_combat::{batch, trials::estimate, Encounter, Phase};
use retail_formulas::fury::controlled::{
    rage::{EquipmentEffects, PlateSlots, RagePlan, SlayerTalents, Weapon},
    ProbeRace,
};
use std::io::{self, BufRead};

fn prepare(
    row: &[f64; 14],
    plate: Option<([u32; 8], EquipmentEffects)>,
    race: ProbeRace,
    entries: &[(u32, u8)],
    talents: Option<&SlayerTalents>,
    execute: bool,
    native: bool,
    raid: retail_formulas::raid::Raid,
) -> Result<RagePlan, retail_formulas::Error> {
    let [crit, haste, mastery, vers, mstr, mdps, ms, mavg, ostr, odps, os, oavg, added, armor] =
        *row;
    if row.iter().any(|x| !x.is_finite() || *x < 0.)
        || row[..4].iter().any(|x| x.fract() != 0.)
        || [ms, os].iter().any(|x| x.fract() != 0.)
    {
        return Err(retail_formulas::Error::Stats);
    }
    let (strength, flask) = if plate.is_some_and(|(_, e)| e.opening_potion) {
        (
            retail_formulas::FURY_FOOD_STRENGTH + retail_formulas::FURY_AUGMENTATION_STRENGTH,
            retail_formulas::FURY_FLASK_MASTERY_RATING,
        )
    } else {
        (0., 0.)
    };
    let (stats, ap) = race.stats(
        mstr + ostr + added + strength,
        [crit, haste, mastery + flask, vers],
        [mdps, odps],
    )?;
    let weapons = [
        Weapon {
            speed_ms: ms as u64,
            average: mavg,
        },
        Weapon {
            speed_ms: os as u64,
            average: oavg,
        },
    ];
    if let Some(tree) = talents {
        if let Some((ids, effects)) = plate {
            return tree.prepare_with_raid(
                stats,
                ap,
                weapons,
                armor,
                PlateSlots(ids),
                effects,
                raid,
            );
        }
        return tree.prepare_with_armor(stats, ap, weapons, armor);
    }
    let build = if native {
        RagePlan::default_control
    } else if execute {
        RagePlan::execute_control
    } else {
        RagePlan::with_talents
    };
    build(stats, ap, weapons, entries)
}
fn parse_entry(arg: &str) -> Result<(u32, u8), String> {
    let (key, rank) = arg.split_once(':').unwrap_or((arg, "1"));
    let id = key
        .parse()
        .map_err(|_| format!("Invalid talent entry {arg}"))?;
    let rank = rank.parse().map_err(|_| format!("Invalid rank {arg}"))?;
    retail_formulas::select(72, &[(id, rank)])
        .map_err(|e| format!("Invalid Fury talent {arg}: {e:?}"))?;
    Ok((id, rank))
}

#[test]
fn ranked_entries_are_validated() {
    assert_eq!(parse_entry("112296").unwrap(), (112296, 1));
    assert_eq!(parse_entry("112296:2").unwrap(), (112296, 2));
    for invalid in ["112296:0", "112296:3", "112296:2:1", "junk", "137004:2"] {
        assert!(parse_entry(invalid).is_err());
    }
}

#[derive(Default)]
struct Breakdown {
    total: f64,
    spells: std::collections::BTreeMap<u32, f64>,
}
impl retail_combat::Sink for Breakdown {
    fn record(&mut self, _: u64, e: retail_combat::Event) {
        if e.kind == retail_combat::Kind::Damage {
            self.total += e.amount;
            *self.spells.entry(e.spell).or_default() += e.amount;
        }
    }
}

fn main() {
    let mut args = std::env::args().skip(1);
    let workers = args.next().unwrap().parse().unwrap();
    let trials = args.next().unwrap().parse().unwrap();
    let seed = args.next().unwrap().parse().unwrap();
    let mut args = args.peekable();
    let native = args.next_if(|arg| arg == "--native").is_some();
    let seconds: u64 = if native {
        args.next().unwrap().parse().unwrap()
    } else {
        210
    };
    assert!((1..=3600).contains(&seconds));
    let phases = args.next_if(|arg| arg == "--phases").is_some();
    let fight = if phases {
        let path = args.next().expect("Expected phase schedule");
        let text = std::fs::read_to_string(path).expect("Cannot read phase schedule");
        let schedule = retail_combat::scenario::parse(&text).expect("Invalid phase schedule");
        assert_eq!(
            schedule.duration(),
            seconds * 1000,
            "Schedule duration mismatch"
        );
        schedule
    } else {
        Encounter::new(vec![Phase {
            duration: seconds * 1000,
            enemies: vec![1],
            moving: false,
            in_melee: true,
        }])
        .unwrap()
    };
    let approach = args
        .next_if(|a| a == "--approach")
        .map(|_| args.next().unwrap().parse::<f64>().unwrap());
    let diagnostics = args.next_if(|a| a == "--contact-metrics").is_some();
    let effect_counts = args.next_if(|a| a == "--effect-counts").is_some();
    let hunt_counts = args.next_if(|a| a == "--hunt-counts").is_some();
    let sky_counts = args.next_if(|a| a == "--sky-counts").is_some();
    let details = args.next_if(|a| a == "--spell-dps").is_some();
    let area_probe = args.next_if(|arg| arg == "--area-probe").is_some();
    let bloodlust = args.next_if(|arg| arg == "--bloodlust-ms").map(|_| {
        let start = args
            .next()
            .expect("Missing Bloodlust activation time")
            .parse()
            .unwrap();
        retail_formulas::raid::Bloodlust::at(start).unwrap()
    });
    let mut raid = retail_formulas::raid::Raid {
        bloodlust,
        ..Default::default()
    };
    let passives = args.next_if(|arg| arg == "--raid").is_some();
    if passives {
        for name in args.next().expect("Expected raid effects").split(',') {
            match name {
                "combined" => {
                    raid = retail_formulas::raid::Raid {
                        bloodlust,
                        skyfury: raid.skyfury,
                        ..retail_formulas::raid::Raid::PASSIVES
                    }
                }
                "skyfury" => raid.skyfury = retail_formulas::raid::Skyfury::Full,
                "skyfury_mastery" => raid.skyfury = retail_formulas::raid::Skyfury::MasteryOnly,
                "skyfury_proc" => raid.skyfury = retail_formulas::raid::Skyfury::RepeatsOnly,
                "battle_shout" => raid.battle_shout = true,
                "mark_of_the_wild" => raid.mark_of_the_wild = true,
                "mystic_touch" => raid.mystic_touch = true,
                "hunters_mark" => raid.hunters_mark = true,
                "chaos_brand" => raid.chaos_brand = true,
                _ => panic!("Unsupported raid effect {name}"),
            }
        }
    }
    let skip_call = args.next_if(|a| a == "--skip-call").is_some();
    let provisions = args.next_if(|arg| arg == "--provisions").is_some();
    let mid2 = args.next_if(|a| a == "--mid2").is_some();
    let market = args.next_if(|arg| arg == "--market-effects").is_some();
    // M104 isolated control. Never infer a deck from the aggregate stat row.
    let hunt = args.next_if(|arg| arg == "--hunt-220").map(|_| {
        use retail_formulas::{enchants::Hunt, trinkets::hunt::Deck};
        let mode = match args.next().as_deref() {
            Some("raid") => Hunt::Raid,
            Some("beast") => Hunt::Beast,
            Some("humanoid") => Hunt::Humanoid,
            _ => panic!("unexpected Hunt target"),
        };
        Deck::checked(245829, 220, &[13669], mode).unwrap()
    });
    let trinkets = args.next_if(|arg| arg == "--trinket-effects").is_some();
    let weapons = mid2 || trinkets || args.next_if(|arg| arg == "--weapon-effects").is_some();
    let rings = weapons || args.next_if(|arg| arg == "--gear-effects").is_some();
    let equipped = rings || args.next_if(|arg| arg == "--plate-effects").is_some();
    let plate = market || equipped || args.next_if(|arg| arg == "--plate-stats").is_some();
    assert!(
        (!passives && bloodlust.is_none()) || (plate && native),
        "Raid effects require native plate inputs"
    );
    let expanded = plate || args.next_if(|arg| arg == "--profile-stats").is_some();
    let mut race = ProbeRace::Human;
    let talents = if expanded || args.next_if(|arg| arg == "--talents").is_some() {
        assert!(native, "Talent imports require --native and a duration");
        let text =
            std::fs::read_to_string(args.next().expect("Expected a talent profile")).unwrap();
        assert!(
            args.peek().is_none(),
            "Cannot mix an imported build with overrides"
        );
        if expanded {
            race = ProbeRace::from_profile(&text).expect("Unsupported race, spec or level");
        }
        let Some(retail_formulas::roster::Build::Slayer {
            talents,
            mid2: uses_runes,
        }) = retail_formulas::roster::get(72)
            .expect("missing spec")
            .prepare(&text)
        else {
            panic!("Unsupported Slayer build")
        };
        assert_eq!(mid2, uses_runes, "Unexpected Omnium selection");
        Some(talents)
    } else {
        None
    };
    let talents = if area_probe {
        assert!(
            approach.is_none() && (trinkets || mid2),
            "Area probes require equipped MID profiles in melee"
        );
        talents.map(SlayerTalents::area_probe)
    } else {
        talents
    };
    let execute = args.next_if(|arg| arg == "--execute").is_some();
    let entries: Vec<_> = args
        .map(|arg| parse_entry(&arg))
        .collect::<Result<_, _>>()
        .unwrap();
    retail_formulas::select(72, &entries).expect("Incompatible talent entries");
    if race == ProbeRace::MagharOrc {
        assert!(
            market && seconds == 120 && !phases && !area_probe && approach.is_none(),
            "Only a stationary single-use Ancestral Call is checked"
        );
    }
    if hunt.is_some() || hunt_counts {
        assert!(market && provisions && !skip_call && race == ProbeRace::MagharOrc);
        assert!(!hunt_counts || !(effect_counts || diagnostics || sky_counts || details));
    }
    assert!(!skip_call || race == ProbeRace::MagharOrc);
    assert!(!effect_counts || !(diagnostics || sky_counts || details));
    if provisions {
        assert!(
            market
                && !mid2
                && !equipped
                && matches!(race, ProbeRace::Dwarf | ProbeRace::MagharOrc)
                && seconds == 120
                && !phases
                && !area_probe
                && approach.is_none()
                && seconds * 1000 < retail_formulas::FURY_POTION_COOLDOWN_MS,
            "Provisions require a stationary market control"
        );
    }
    let rows: Vec<([f64; 14], Option<([u32; 8], EquipmentEffects)>)> = io::stdin()
        .lock()
        .lines()
        .map(|line| {
            let mut values = line
                .unwrap()
                .split_whitespace()
                .map(|s| s.parse().unwrap())
                .collect::<Vec<_>>();
            if !expanded {
                values.extend([0., 0.]);
            }
            let ids = plate.then(|| {
                let mut effects = EquipmentEffects::default();
                if market {
                    effects.opening_potion = provisions;
                    effects.hunt_deck = hunt;
                    // Optional M104 extension after the unchanged 31 market
                    // fields. Validate the incoming ID, client level, bonus
                    // and slot against the retained trinket before scoring.
                    if values.len() == 35 {
                        use retail_formulas::{enchants::Hunt, trinkets::hunt::Deck};
                        assert!(
                            hunt.is_none()
                                && provisions
                                && !skip_call
                                && race == ProbeRace::MagharOrc
                        );
                        assert_eq!(values[31..34], [245829., 220., 13669.]);
                        assert!(matches!(
                            (values[34], values[23], values[29]),
                            (1., 318., 0.) | (2., 0., 321.)
                        ));
                        effects.hunt_deck =
                            Some(Deck::checked(245829, 220, &[13669], Hunt::Raid).unwrap());
                        values.truncate(31);
                    }
                    // Extended market rows add one haste trinket and an
                    // off-hand enchant after the seven original effect fields.
                    if values.len() == 31 {
                        assert!(
                            matches!(values[29], 0. | 321.) && matches!(values[30], 0. | 7983.)
                        );
                        effects.keeper_level = (values[29] != 0.).then_some(321);
                        effects.weapon_enchants[1] = (values[30] != 0.).then_some(7983);
                        values.truncate(29);
                    }
                    if provisions {
                        assert_eq!(values.len(), 29, "Missing armor drivers");
                    }
                    if values.len() == 29 {
                        for (flag, n) in
                            [&mut effects.venomcursed.legs, &mut effects.venomcursed.neck]
                                .into_iter()
                                .zip(values.drain(27..))
                        {
                            assert!(n == 0. || n == 344., "Unexpected Venomcursed level");
                            *flag = n != 0.;
                        }
                    }
                    assert_eq!(values.len(), 27);
                    let level = |n: f64, allowed: &[u32]| {
                        assert!(
                            n == 0. || allowed.iter().any(|&v| n == f64::from(v)),
                            "Unexpected market effect level"
                        );
                        (n != 0.).then_some(n as u32)
                    };
                    effects.ulatek_level = level(values[22], &[344]);
                    effects.guillotine_level = level(values[23], &[318, 344]);
                    effects.venomfang_level = level(values[24], &[334, 344]);
                    effects.ritual_level = level(values[25], &[331]);
                    effects.arcanoweave_level = level(values[26], &[331]);
                    values.truncate(22);
                }
                if equipped {
                    let level = |n: f64| {
                        assert!(n >= 0. && n <= u32::MAX as f64 && n.fract() == 0.);
                        (n > 0.).then_some(n as u32)
                    };
                    if mid2 {
                        assert_eq!(values.len(), 29);
                        assert_eq!(values[22..26], [331., 0., 7967., 7967.]);
                        assert_eq!(values[28], 0.);
                        effects.mid2 = Some(true);
                        effects.venomfang_level = Some(344);
                        effects.guillotine_level = Some(344);
                        effects.ulatek_level = Some(344);
                        effects.ritual_level = Some(331);
                    }
                    if trinkets {
                        assert_eq!(values.len(), 33);
                        for (slot, pair) in effects
                            .trinkets
                            .iter_mut()
                            .zip(values[29..].chunks_exact(2))
                        {
                            *slot = match (level(pair[0]), level(pair[1])) {
                                (None, None) => None,
                                (Some(id), Some(ilvl)) => Some((id, ilvl)),
                                _ => panic!("Incomplete trinket"),
                            };
                        }
                        values.truncate(29);
                    }
                    if weapons {
                        assert_eq!(values.len(), 29);
                        effects.weapon_enchants = [level(values[26]), level(values[27])];
                        effects.hunt = match level(values[28]) {
                            None => None,
                            Some(1245054) => Some(retail_formulas::enchants::Hunt::Raid),
                            _ => panic!("Unsupported weapon effect"),
                        };
                        values.truncate(26);
                    }
                    if rings {
                        assert_eq!(values.len(), 26);
                        effects.ring_enchants = [level(values[24]), level(values[25])];
                        values.truncate(24);
                    }
                    assert_eq!(values.len(), 24);
                    effects.voidclaw_level = level(values.pop().unwrap());
                    effects.arcanoweave_level = level(values.pop().unwrap());
                }
                let keys = values
                    .split_off(14)
                    .into_iter()
                    .map(|n| {
                        assert!(n > 0. && n <= u32::MAX as f64 && n.fract() == 0.);
                        n as u32
                    })
                    .collect::<Vec<_>>()
                    .try_into()
                    .expect("Expected eight plate IDs");
                (keys, effects)
            });
            (values.try_into().unwrap(), ids)
        })
        .collect();
    // Only the market importer asserts that non-tier plate effects have
    // been resolved. Reuse an identical fight within this batch, while
    // retaining every original order and receipt for the caller.
    let mut index = std::collections::HashMap::new();
    let mut inputs = Vec::new();
    let positions: Vec<usize> = rows
        .iter()
        .map(|row| {
            let next = inputs.len();
            if market {
                let (ids, effects) = row.1.unwrap();
                let key = (
                    row.0.map(f64::to_bits),
                    PlateSlots(ids)
                        .combat_ids(effects)
                        .expect("Invalid plate IDs"),
                    effects,
                );
                let pos = *index.entry(key).or_insert(next);
                if pos != next {
                    return pos;
                }
            }
            inputs.push(*row);
            next
        })
        .collect();
    if provisions {
        eprintln!(
            "Fury market inputs {} distinct fights {}",
            rows.len(),
            inputs.len()
        );
    }
    let scores = batch::evaluate(&inputs, workers, |row| {
        let plan = prepare(
            &row.0,
            row.1,
            race,
            &entries,
            talents.as_ref(),
            execute,
            native,
            raid,
        )
        .map_err(|_| retail_combat::Error::Unsupported)?;
        let plan = if skip_call {
            plan.without_ancestral_call()
        } else {
            plan
        };
        let plan = if let Some(yards) = approach {
            plan.with_approach(yards)
                .map_err(|_| retail_combat::Error::Unsupported)?
        } else {
            plan
        };
        let mut parts = Breakdown::default();
        let mut counters = [0u64; 3];
        let mut swings = [0u64; 4];
        let score = estimate(trials, |trial| {
            let mut actor = plan.start(seed, trial);
            let dps = if details {
                parts.total = 0.;
                fight.run(&mut actor, &mut parts)?;
                parts.total / seconds as f64
            } else {
                fight.dps(&mut actor)?
            };
            if diagnostics {
                counters[0] += u64::from(
                    actor
                        .charge_casts()
                        .ok_or(retail_combat::Error::Unsupported)?,
                );
                counters[1] += u64::from(actor.white_swings);
                counters[2] += actor.rampages as u64;
            }
            if hunt_counts {
                if let Some((mastery, proc)) = &actor.hunt_proc {
                    counters[0] += u64::from(proc.starts);
                    counters[1] += u64::from(proc.refreshes);
                    counters[2] += proc.uptime;
                    swings[usize::from(*mastery)] += 1;
                }
                swings[2] += actor.rampages as u64;
                swings[3] += u64::from(actor.hand_swings[0]);
            }
            if effect_counts {
                if let Some(k) = &actor.keeper {
                    counters[0] += u64::from(k.starts);
                    counters[1] += u64::from(k.refreshes);
                    counters[2] += actor.keeper_ms;
                }
                if let Some(i) = actor.ancestral_stat {
                    swings[i] += 1;
                }
            }
            if sky_counts {
                for hand in 0..2 {
                    swings[hand * 2] += u64::from(actor.skyfury.procs[hand]);
                    swings[hand * 2 + 1] += u64::from(actor.hand_swings[hand]);
                }
            }
            Ok(dps)
        })?;
        Ok::<_, retail_combat::Error>((score, counters, parts.spells, swings))
    })
    .unwrap();
    for pos in positions {
        let (s, counters, parts, swings) = &scores[pos];
        if hunt_counts {
            let [starts, refreshes, ms] = (*counters).map(|v| v as f64 / trials as f64);
            let uptime = ms / (seconds as f64 * 10.);
            let [crit, mastery, rampage, mh] = (*swings).map(|v| v as f64 / trials as f64);
            println!(
                "{:.9} {:.9} {} {starts} {refreshes} {uptime} {crit} {mastery} {rampage} {mh}",
                s.mean, s.se, s.count
            );
            continue;
        }
        if effect_counts {
            let [starts, refreshes, ms] = (*counters).map(|v| v as f64 / trials as f64);
            let uptime = ms / (seconds as f64 * 10.);
            let [crit, haste, mastery, vers] = *swings;
            println!(
                "{:.9} {:.9} {} {starts} {refreshes} {uptime} {crit} {haste} {mastery} {vers}",
                s.mean, s.se, s.count
            );
            continue;
        }
        if sky_counts {
            let [mh, main, oh, off] = (*swings).map(|n| n as f64 / trials as f64);
            println!(
                "{:.9} {:.9} {} {mh} {main} {oh} {off}",
                s.mean, s.se, s.count
            );
            continue;
        }
        if details {
            print!("{:.9} {:.9} {}", s.mean, s.se, s.count);
            for (id, amount) in parts {
                print!(" {id}={:.9}", amount / trials as f64 / seconds as f64);
            }
            println!();
            continue;
        }
        if diagnostics {
            let [charges, swings, rampages] = (*counters).map(|n| n as f64 / trials as f64);
            println!(
                "{:.9} {:.9} {} {charges} {swings} {rampages}",
                s.mean, s.se, s.count
            );
            continue;
        }
        println!("{:.9} {:.9} {}", s.mean, s.se, s.count);
    }
}
