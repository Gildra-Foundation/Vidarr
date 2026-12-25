//! Replay native vectors only after resolving an item from the offline tables.
use retail_formulas::{
    hybrid::NativeConversion,
    market_allocations::{AllocationTables, StatModifiers},
    market_level::{LevelError, LevelInput, LevelTables},
    market_weapon::WeaponTables,
};
use std::{
    collections::BTreeMap,
    io::{self, BufRead, Write},
    time::Instant,
};
fn main() {
    let start = Instant::now();
    let mut args = std::env::args().skip(1);
    let mut load = || std::fs::read_to_string(args.next().unwrap()).unwrap();
    let levels = LevelTables::parse(&load()).expect("invalid level cache");
    let weapons = WeaponTables::parse(&load()).expect("invalid weapon cache");
    let stats = AllocationTables::parse(&load()).expect("invalid allocation cache");
    let ready = Instant::now();
    // Original M49 wire data omitted four legacy raw fields. M50
    // re-probed them independently for each exact variant.
    let mode = args.next();
    let offline = mode.as_deref() == Some("--resolve");
    let mut out = io::BufWriter::new(io::stdout().lock());
    let mut repaired = mode
        .filter(|_| !offline)
        .map(|p| io::BufReader::new(std::fs::File::open(p).unwrap()).lines());
    let mut filled = 0;
    let mut counts = BTreeMap::new();
    let mut bonuses = Vec::with_capacity(64);
    let mut actor = None;
    let mut previous = 0;
    for line in io::stdin().lock().lines() {
        let line = line.unwrap();
        let mut fields = line.split_whitespace();
        let spec = fields.next().unwrap().parse::<u16>().unwrap();
        if spec != previous {
            actor = NativeConversion::for_spec(spec);
            previous = spec;
        }
        let name = fields.next().unwrap();
        let key = fields.next().unwrap();
        let (status, expected_level) = if offline {
            ("", 0)
        } else {
            (
                fields.next().unwrap(),
                fields.next().unwrap().parse::<u32>().unwrap(),
            )
        };
        let mut read = || fields.next().unwrap().parse::<i32>().unwrap();
        let (item, drop_level, tuning) = (read(), read(), read());
        let mods = StatModifiers {
            crafted: [read(), read()],
            redirect: read(),
        };
        let n = read();
        assert!((0..=64).contains(&n));
        bonuses.clear();
        bonuses.extend((0..n).map(|_| read()));
        let input = LevelInput {
            item,
            drop_level,
            tuning,
            crafted_or_redirected: false,
            bonuses: &bonuses,
        };
        let actual = stats.resolve(&levels, &weapons, input, mods);
        if offline {
            assert!(fields.next().is_none(), "unexpected input columns");
            write!(out, "{spec} {name} {key} ").unwrap();
            let class = match actual {
                Ok((budget, s)) => {
                    if let Some(values) = actor.and_then(|conversion| s.applied(conversion)) {
                        write!(
                            out,
                            "stats {} {} {} {} {} {} {}",
                            budget.scaling.level,
                            budget.scaling.required,
                            budget.scaling.quality,
                            budget.class,
                            budget.subclass,
                            budget.inventory,
                            s.socket
                        )
                        .unwrap();
                        for value in values {
                            write!(out, " {value}").unwrap();
                        }
                        if let Some(w) = budget.weapon {
                            write!(
                                out,
                                " {} {} {} {} {}",
                                w.min, w.max, w.speed, w.tooltip_dps, w.combat_dps
                            )
                            .unwrap();
                        }
                        writeln!(out).unwrap();
                        "stats"
                    } else {
                        writeln!(out, "fallback UnsupportedConversion").unwrap();
                        "fallback"
                    }
                }
                Err(reason) => {
                    writeln!(out, "fallback {reason:?}").unwrap();
                    "fallback"
                }
            };
            *counts.entry(class).or_insert(0usize) += 1;
            continue;
        }
        let status = match actual {
            Err(LevelError::OutOfRange(n))
                if status == "invalid_level" && n as u32 == expected_level =>
            {
                "invalid"
            }
            Err(LevelError::UnknownTuning) if status == "native_error" => "unverified_tuning",
            Ok((_, s)) if status == "native_resolved" => {
                let a = s.armor;
                let raw = [
                    a.level,
                    a.quality,
                    a.class,
                    a.subclass,
                    a.inventory,
                    s.socket,
                ]
                .into_iter()
                .chain(s.primary.fixed)
                .chain(s.primary.hybrid)
                .chain([s.stamina])
                .chain(s.ratings)
                .chain([s.bonus_armor])
                .chain(s.legacy);
                let applied = s.applied(actor.expect("unknown actor"));
                let mut matched = applied.is_some();
                if !matched {
                    println!("{name} {key} {item} unsupported socket {}", s.socket);
                }
                let donor = repaired
                    .as_mut()
                    .map(|stream| stream.next().expect("missing M50 row").unwrap());
                let mut reference = donor.as_deref().map(|s| s.split_whitespace());
                if let Some(r) = &mut reference {
                    assert_eq!(r.next().unwrap().parse::<u16>().unwrap(), spec);
                    assert_eq!(r.next(), Some(name));
                    assert_eq!(r.next(), Some(key));
                }
                for (i, v) in raw.chain(applied.unwrap_or([0; 46])).enumerate() {
                    let mut expected = fields.next().unwrap().parse::<u32>().unwrap();
                    if let Some(r) = &mut reference {
                        let check = r.next().unwrap().parse::<u32>().unwrap();
                        if (22..26).contains(&i) && expected == 0 && check != 0 {
                            filled += 1;
                            expected = check;
                        } else {
                            assert_eq!(expected, check, "M50 drift {name} {key} {i}");
                        }
                    }
                    if v != expected {
                        matched = false;
                        println!("{name} {key} {item} {i} {v} {expected}");
                    }
                }
                if let Some(mut r) = reference {
                    assert!(r.next().is_none());
                }
                if matched {
                    "matched"
                } else {
                    "mismatch"
                }
            }
            _ => {
                println!("{name} {key} {item} {status} {actual:?}");
                "mismatch"
            }
        };
        if status != "mismatch" {
            assert!(fields.next().is_none());
        }
        *counts.entry(status).or_insert(0usize) += 1;
    }
    out.flush().unwrap();
    if let Some(mut r) = repaired {
        assert!(r.next().is_none());
    }
    eprintln!("{counts:?} restored_legacy_fields={filled}");
    eprintln!(
        "load {:?} stream and compare {:?}",
        ready - start,
        ready.elapsed()
    );
    assert!(!counts.is_empty() && !counts.contains_key("mismatch"));
}
