use retail_formulas::{loadout::decode, spec, Error};
use std::collections::{BTreeMap, BTreeSet};

fn header(text: &str) -> u16 {
    let alphabet = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut bits = 0u32;
    for (i, c) in text.as_bytes()[..4].iter().enumerate() {
        bits |= (alphabet.iter().position(|&x| x == *c).unwrap() as u32) << (i * 6);
    }
    (bits >> 8) as u16
}

#[test]
fn live_loadouts() {
    let mut failures = Vec::new();
    let mut counts = [0usize; 2];
    let mut specs = BTreeSet::new();
    let mut padded = 0;
    for row in include_str!("loadouts.csv").lines().skip(1) {
        let cols: Vec<_> = row.split(',').collect();
        let id = header(cols[1]);
        let class = spec(id).unwrap();
        assert_eq!(
            class.nodes.len(),
            cols[2].parse::<usize>().unwrap(),
            "{}",
            cols[0]
        );
        let decoded =
            retail_formulas::loadout::from_simc_profile(id, &format!("talents={}", cols[1]));
        let reject = cols[3] == "rejected";
        counts[usize::from(reject)] += 1;
        if reject {
            if decoded.is_ok() {
                failures.push(format!("{} accepted", cols[0]));
            }
            continue;
        }
        let Ok(selected) = decoded else {
            failures.push(format!("{} {:?}", cols[0], decoded.err()));
            continue;
        };
        specs.insert(id);
        if selected.padding_delta != 0 {
            padded += 1;
            assert!(decode(id, cols[1]).is_err());
        }
        let mut got = BTreeMap::new();
        let hero = selected
            .active
            .iter()
            .find(|t| t.talent().tree == 4)
            .map(|t| t.talent().hero);
        for &(e, r) in &selected.allocated {
            let talent = retail_formulas::talent(e).unwrap();
            got.entry(talent.node).or_insert((e, r));
            assert_eq!(
                selected
                    .active
                    .iter()
                    .any(|a| a.talent().entry == e && a.rank() == r),
                talent.tree != 3 || Some(talent.hero) == hero
            );
        }
        for item in cols[3].split_whitespace() {
            let (entry, rank) = item.split_once(':').unwrap();
            let entry = entry.parse::<u32>().unwrap();
            let rank = rank.parse::<u8>().unwrap();
            let index = class
                .nodes
                .iter()
                .find(|node| node.contains(&entry))
                .unwrap();
            let node = retail_formulas::talent(entry).unwrap().node;
            let (actual, r) = got.remove(&node).unwrap_or_default();
            // The Live debug message reports the remaining rank, zero
            // after distributing a tiered talent across its entries.
            if actual != entry || (rank > 0 && rank != r) || (rank == 0 && index.len() == 1) {
                failures.push(format!("{} {entry}:{rank} got {actual}:{r}", cols[0]));
            }
        }
        assert!(got.is_empty(), "{} {:?}", cols[0], got);
    }
    println!("profiles {counts:?}, accepted specs {}", specs.len());
    assert_eq!(counts, [76, 18]);
    assert_eq!((specs.len(), padded), (32, 4));
    assert!(failures.is_empty(), "{failures:?}");
}

#[test]
fn invalid_inputs() {
    let s = include_str!("loadouts.csv")
        .lines()
        .find(|x| x.starts_with("MID2_Warrior_Fury,"))
        .unwrap()
        .split(',')
        .nth(1)
        .unwrap();
    assert_eq!(decode(71, s).err(), Some(Error::Spec));
    for invalid in [
        "",
        &s[..s.len() - 1],
        &format!("{s}!"),
        &format!("{s}A"),
        &s.replacen('C', "B", 1),
    ] {
        assert!(decode(72, invalid).is_err());
    }
}

#[test]
fn hero_exports() {
    let mut builds = BTreeSet::new();
    for row in include_str!("exports.csv").lines().skip(1) {
        let fields: Vec<_> = row.split(',').collect();
        let id = fields[0].parse::<u16>().unwrap();
        let tree = fields[1].parse::<u16>().unwrap();
        let entry = fields[2].parse::<u32>().unwrap();
        assert!(builds.insert((id, tree)));
        if fields[4] == "rejected" {
            assert_eq!(id, 105);
            assert_eq!(decode(id, fields[3]).err(), Some(Error::Spec));
            continue;
        }
        assert_eq!(fields[4], "ok");
        let build = decode(id, fields[3]).unwrap_or_else(|e| panic!("{id}/{tree}: {e:?}"));
        let spec = spec(id).unwrap();
        let mut expected = BTreeSet::from([entry]);
        for &(hero, key) in spec.grants {
            if hero == 0 || hero == tree {
                expected.insert(key);
            }
        }
        let mut selectors = 0;
        for t in &build.active {
            if t.talent().tree == 4 {
                assert_eq!(t.talent().hero, tree);
                assert_eq!(t.effects().count(), 0);
                selectors += 1;
            } else {
                assert!(
                    expected.remove(&t.talent().entry),
                    "{id} {tree} {}",
                    t.talent().name
                );
            }
        }
        assert_eq!(selectors, 1);
        assert!(expected.is_empty(), "{id}/{tree} {expected:?}");
    }
    assert_eq!(builds.len(), 80);
}

#[test]
fn fury_tiers_and_inactive_starter() {
    let s = include_str!("loadouts.csv")
        .lines()
        .find(|x| x.starts_with("MID2_Warrior_Fury,"))
        .unwrap()
        .split(',')
        .nth(1)
        .unwrap();
    let build = decode(72, s).unwrap();
    assert!(build.allocated.contains(&(117400, 1)));
    assert!(!build.active.iter().any(|a| a.talent().entry == 117400));
    for (entry, rank) in [(137004, 1), (137003, 2), (137002, 1), (117411, 1)] {
        assert!(
            build
                .active
                .iter()
                .any(|a| a.talent().entry == entry && a.rank() == rank),
            "{entry}"
        );
    }
}

#[test]
fn archived_actor_retains_omnium_and_rejects_overrides() {
    use retail_formulas::loadout::{from_profile, from_simc_profile};
    let text = include_str!("loadouts.csv")
        .lines()
        .find(|row| row.starts_with("MID2_Hunter_Marksmanship,"))
        .unwrap()
        .split(',')
        .nth(1)
        .unwrap();
    let actor =
        format!("talents={text}\nomnium_talents=136822:1/136819:1/136817:1/136818:1/136814:1");
    assert!(from_profile(254, &actor).is_err());
    let build = from_simc_profile(254, &actor).unwrap();
    assert!(build.padding_delta > 0);
    let extra = build
        .active
        .iter()
        .map(|s| s.talent())
        .filter(|t| t.tree == 6)
        .map(|t| t.entry)
        .collect::<BTreeSet<_>>();
    assert_eq!(
        extra,
        BTreeSet::from([136822, 136819, 136817, 136818, 136814])
    );
    for field in [
        "talents=",
        "spec_talents+=/rapid_fire:1",
        "omnium_talents=136822:1",
    ] {
        assert!(from_simc_profile(254, &format!("{actor}\n{field}")).is_err());
    }
    assert!(from_simc_profile(254, &format!("talents={text}\nomnium_talents=128404:1")).is_err());
}

#[test]
fn sentinel_audit_tracks_the_combat_parser() {
    use retail_formulas::{loadout::decode_simc, marks::Sentinel};
    let code = include_str!("loadouts.csv")
        .lines()
        .find(|row| row.starts_with("MID2_Hunter_Marksmanship,"))
        .unwrap()
        .split(',')
        .nth(1)
        .unwrap();
    let build = decode_simc(254, code).unwrap();
    let gaps = Sentinel::coverage(&build);
    assert!(gaps.missing.is_empty());
    assert!(!gaps.unsupported.contains(&117570)); // Moon's Blessing (hero)
    let selected = |b: &retail_formulas::loadout::Loadout| {
        b.active
            .iter()
            .filter(|x| x.talent().tree == 2)
            .map(|x| (x.talent().entry, x.rank()))
            .collect::<BTreeMap<_, _>>()
    };
    let ranks = selected(&build);
    assert_eq!(ranks.len(), 32);
    assert!(ranks.keys().all(|entry| !gaps.unsupported.contains(entry)));
    let both = include_str!("finish_trace.txt")
        .lines()
        .nth(12)
        .unwrap()
        .split_whitespace()
        .next()
        .unwrap();
    assert_eq!(ranks, selected(&decode_simc(254, both).unwrap()));
    let class = include_str!("marks_class_trace.txt")
        .split_whitespace()
        .next()
        .unwrap();
    let trees = |b: &retail_formulas::loadout::Loadout| {
        b.active
            .iter()
            .filter(|x| matches!(x.talent().tree, 1 | 2))
            .map(|x| (x.talent().entry, x.rank()))
            .collect::<BTreeMap<_, _>>()
    };
    let chosen = trees(&build);
    assert_eq!(chosen, trees(&decode_simc(254, class).unwrap()));
    assert!(chosen.keys().all(|entry| !gaps.unsupported.contains(entry)));
    let hero = include_str!("marks_chakram_trace.txt")
        .lines()
        .last()
        .unwrap()
        .split_whitespace()
        .next()
        .unwrap();
    let hero_build = decode_simc(254, hero).unwrap();
    assert_eq!(chosen, trees(&hero_build));
    let hero_ranks = |b: &retail_formulas::loadout::Loadout| {
        b.active
            .iter()
            .filter(|x| x.talent().tree == 3)
            .map(|x| (x.talent().entry, x.rank()))
            .collect::<BTreeMap<_, _>>()
    };
    assert_eq!(hero_ranks(&build), hero_ranks(&hero_build));
    assert!(gaps.unsupported.is_empty());
    assert!(Sentinel::decode(both).is_ok());
    assert_eq!(
        Sentinel::decode(code).unwrap(),
        Sentinel::decode(hero).unwrap()
    );
    let archive = retail_formulas::loadout::from_simc_profile(
        254,
        &format!("talents={code}\nomnium_talents=136822:1/136819:1/136817:1/136818:1/136814:1"),
    )
    .unwrap();
    assert!(Sentinel::coverage(&archive).unsupported.is_empty());
    assert!(Sentinel::from_simc_profile(&format!(
        "talents={code}\nomnium_talents=136822:1/136819:1"
    ))
    .is_err());
    assert!(Sentinel::from_simc_profile(&format!(
        "talents={code}\nomnium_talents=136822:1/136823:1/136817:1/136818:1/136814:1"
    ))
    .is_err());
    for line in include_str!("explosive_trace.txt")
        .lines()
        .chain(include_str!("kill_trace.txt").lines())
        .chain(include_str!("volley_trace.txt").lines())
        .chain(include_str!("vision_trace.txt").lines())
        .chain(include_str!("volume_trace.txt").lines())
        .chain(include_str!("finish_trace.txt").lines())
        .chain(include_str!("marks_class_trace.txt").lines())
        .chain(include_str!("marks_hero_trace.txt").lines())
        .chain(include_str!("marks_stars_trace.txt").lines())
        .chain(include_str!("marks_moon_trace.txt").lines())
        .chain(include_str!("marks_storm_trace.txt").lines())
        .chain(include_str!("marks_armaments_trace.txt").lines())
        .chain(include_str!("marks_chakram_trace.txt").lines())
    {
        let code = line.split_whitespace().next().unwrap();
        let gaps = Sentinel::coverage(&decode_simc(254, code).unwrap());
        assert!(gaps.missing.is_empty() && gaps.unsupported.is_empty());
        assert!(Sentinel::decode(code).is_ok());
    }
}
