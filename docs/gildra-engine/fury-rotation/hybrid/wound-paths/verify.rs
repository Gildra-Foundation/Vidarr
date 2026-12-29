//! Run the four previously validated complete Thane builds under both
//! profile stat blocks. The optional fourth argument receives linear
//! rewards only. Both binaries emit the same forecast columns.
use retail_formulas::fury::{
    priority::Branch,
    profile::Control,
    rotation::hybrid::{Horizon, SlayerTiming},
    tree,
};
#[cfg(audit)]
use std::io::Write;

fn main() {
    let args: Vec<_> = std::env::args().skip(1).collect();
    let workers = args[0].parse().unwrap();
    let seed = args[1].parse().unwrap();
    let groups = args[2].parse().unwrap();
    #[cfg(audit)]
    let mut trace = std::io::BufWriter::new(std::fs::File::create_new(&args[3]).unwrap());
    #[cfg(audit)]
    writeln!(
        trace,
        "profile,case,seed,groups,stack,mode,ticks,strength,weapon_dps,crit,versatility,mastery"
    )
    .unwrap();
    println!("profile,case,seed,groups,avatar,snap,reck_casts,avatar_casts,dps,se,gushing_dps,applications");
    let cases = include_str!("../rank-paths/cases.tsv")
        .lines()
        .skip(1)
        .filter_map(|line| {
            let f = line.split('\t').collect::<Vec<_>>();
            let name = f[0]
                .strip_prefix("Thane-")?
                .strip_suffix("-1")?
                .parse::<u32>()
                .ok()?;
            if !matches!(name, 112285 | 117382 | 117394 | 118833) {
                return None;
            }
            let tree = tree::decode(f[3], 90).unwrap();
            assert_eq!(tree.limit, tree.spent);
            let has = |entry, rank| {
                tree.selected
                    .active
                    .iter()
                    .any(|t| t.talent().entry == entry && t.rank() == rank)
            };
            for id in [112270, 112271, 112281, 134033, 137004] {
                assert!(has(id, 1));
            }
            assert!(has(112240, 2) && !has(119112, 1));
            Some((name, f[3], has(112285, 1), has(118833, 1)))
        })
        .collect::<Vec<_>>();
    assert_eq!(cases.len(), 4);
    for (actor, source) in [
        (
            Control::Mid1,
            include_str!("../../../../../standalone/fury-poc/inputs/MID1.simc"),
        ),
        (
            Control::Mid2,
            include_str!("../../../../../standalone/fury-poc/inputs/MID2.simc"),
        ),
    ] {
        let old = source
            .lines()
            .find(|line| line.starts_with("talents="))
            .unwrap();
        let profiles = cases
            .iter()
            .map(|&(_, code, _, _)| {
                let p = actor
                    .load_static(&source.replacen(old, &format!("talents={code}"), 1))
                    .unwrap();
                assert_eq!(p.branch(), Branch::Thane);
                assert_eq!(
                    p.excluded_omnium().len(),
                    if actor == Control::Mid2 { 5 } else { 0 }
                );
                p
            })
            .collect::<Vec<_>>();
        let inputs = profiles.iter().map(|p| p.candidate()).collect::<Vec<_>>();
        let mut models = Horizon::prepare_thane_variable_charge(&inputs, workers).unwrap();
        for m in &mut models {
            m.set_variable_timing(SlayerTiming::M70).unwrap();
        }
        let estimates = Horizon::compare(&models, 120_000_000, seed, groups, workers)
            .unwrap()
            .0;
        assert_eq!(estimates.len(), cases.len());
        for ((&(name, _, avatar, snap), f), _c) in cases.iter().zip(estimates).zip(inputs) {
            assert!(f.reck_casts > 0. && f.gushing_dps > 0. && f.gushing_applications > 0.);
            assert_eq!(f.avatar_casts > 0., avatar);
            println!(
                "{actor:?},{name},{seed},{groups},{},{},{},{},{},{},{},{}",
                u8::from(avatar),
                u8::from(snap),
                f.reck_casts,
                f.avatar_casts,
                f.dps,
                f.standard_error,
                f.gushing_dps,
                f.gushing_applications
            );
            #[cfg(audit)]
            for (stack, row) in f.slayer_audit.gushing_ticks.iter().enumerate() {
                let (s, _) = _c
                    .build
                    .precombat_with_berserk(_c.race, _c.items, _c.full_plate, stack as u8)
                    .unwrap();
                for (mode, &weight) in row.iter().enumerate() {
                    writeln!(
                        trace,
                        "{actor:?},{name},{seed},{groups},{stack},{mode},{weight},{},{},{},{},{}",
                        s.strength,
                        _c.weapons[0].dps,
                        s.crit,
                        s.damage_versatility,
                        s.mastery_points
                    )
                    .unwrap();
                }
            }
        }
    }
    #[cfg(audit)]
    trace.flush().unwrap();
}
