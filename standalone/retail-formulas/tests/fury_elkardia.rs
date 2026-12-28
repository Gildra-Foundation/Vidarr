#[path = "../examples/support/elkardia.rs"]
mod elkardia;
use elkardia::{matches_profile, GEAR, MAIN, OFF, RACE};

const SOURCE: &str = include_str!("../../fury-poc/hero.simc");

#[test]
fn the_sixteen_static_rows_match_the_original_actor() {
    assert!(matches_profile(SOURCE));
    let entries = elkardia::entries(true, &[]);
    let build = elkardia::control(&entries, 0);
    assert_eq!((build.level(), RACE), (81, "blood_elf"));
    let [stats] = GEAR;
    assert_eq!(
        (stats.strength, stats.armor, stats.bonus_armor),
        (277., 404., 0.)
    );
    assert_eq!(stats.ratings, [327., 208., 236., 31.]);
    for (hand, dps, spread) in [(MAIN, 21.81419_f32, 0.6_f32), (OFF, 19.32565_f32, 0.5_f32)] {
        assert_eq!((hand.speed, hand.dps), (3.6, f64::from(dps)));
        let mean = hand.dps * hand.speed;
        assert_eq!(hand.min, (mean * (1. - f64::from(spread) / 2.)).floor());
        assert_eq!(hand.max, (mean * (1. + f64::from(spread) / 2.)).round());
    }
}

#[test]
fn stale_rows_and_unknown_overrides_fail_closed() {
    let lines: Vec<_> = SOURCE.lines().collect();
    for line in &lines {
        assert!(!matches_profile(&SOURCE.replacen(line, "", 1)), "{line}");
        assert!(!matches_profile(&format!("{SOURCE}\n{line}")), "{line}");
    }
    for (from, to) in [
        ("race=blood_elf", "race=dwarf"),
        ("level=81", "level=82"),
        ("drop_level=81", "drop_level=80"),
        ("bonus_id=13638", "bonus_id=13639"),
        ("id=251883", "id=154117"),
        ("talents=Cg", "talents=Dg"),
    ] {
        assert!(!matches_profile(&SOURCE.replacen(from, to, 1)), "{from}");
    }
    assert!(!matches_profile(&format!("{SOURCE}\ngear_strength=999")));
    let reversed = SOURCE
        .replace("main_hand=", "temp=")
        .replace("off_hand=", "main_hand=")
        .replace("temp=", "off_hand=");
    assert!(!matches_profile(&reversed));
    let rearranged = lines.into_iter().rev().collect::<Vec<_>>().join("\r\n");
    assert!(matches_profile(&format!("# comment\n{rearranged}\n")));
}
