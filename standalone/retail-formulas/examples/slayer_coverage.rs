//! Audit only the talent boundary. Additional checks on race, equipment,
//! scenario and rotation still apply before allowing a native search.
use retail_formulas::{fury::controlled::rage::SlayerTalents, loadout::from_profile, talent};
use std::fmt::Write;

fn inspect(profile: &str) -> Result<String, String> {
    let build = from_profile(72, profile).map_err(|e| format!("Invalid Fury talents: {e:?}"))?;
    let gaps = SlayerTalents::coverage(&build);
    let mut table = String::from("status\ttree\tentry\trank\tname\n");
    for id in gaps.missing {
        let t = talent(id).ok_or("Unknown required talent")?;
        writeln!(table, "missing\t{}\t{id}\t0\t{}", t.tree, t.name).unwrap();
    }
    for selected in build.active {
        let t = selected.talent();
        if gaps.unsupported.contains(&t.entry) {
            writeln!(
                table,
                "unsupported\t{}\t{}\t{}\t{}",
                t.tree,
                t.entry,
                selected.rank(),
                t.name
            )
            .unwrap();
        }
    }
    Ok(table)
}

fn main() -> Result<(), String> {
    let mut args = std::env::args().skip(1);
    let path = args.next().ok_or("Expected one Fury talent profile")?;
    if args.next().is_some() {
        return Err("Expected one Fury talent profile".into());
    }
    print!(
        "{}",
        inspect(&std::fs::read_to_string(path).map_err(|e| e.to_string())?)?
    );
    Ok(())
}

#[test]
fn list_unhandled_nodes_only() {
    let control = inspect(include_str!("../tests/berserk.simc")).unwrap();
    assert_eq!(control.lines().count(), 1);
    let current = inspect(include_str!("../../fury-poc/inputs/MID2.simc")).unwrap();
    assert!(!current.contains("unsupported\t1\t112224\t2\tWild Strikes"));
    assert!(current.contains("unsupported\t6\t136814\t1\tRune of Overload"));
    let thane = inspect(include_str!("../../fury-poc/hero.simc")).unwrap();
    assert!(thane.contains("missing\t3\t117411\t0\tSlayer's Dominance"));
    assert!(inspect("talents=bad").is_err());
}
