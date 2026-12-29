#[allow(dead_code)]
#[path = "../examples/support/mid.rs"]
mod mid;
#[allow(dead_code)]
#[path = "../examples/support/thane.rs"]
mod thane;

use retail_formulas::{
    fury::{
        priority::Branch,
        profile::{Control, Issue},
        rotation::hybrid::Candidate,
    },
    SLOT_NAMES,
};

const ORIGINAL: [(Control, &str); 3] = [
    (Control::Elkardia, include_str!("../../fury-poc/hero.simc")),
    (
        Control::Mid1,
        include_str!("../../fury-poc/inputs/MID1.simc"),
    ),
    (
        Control::Mid2,
        include_str!("../../fury-poc/inputs/MID2.simc"),
    ),
];

fn assert_same(a: Candidate<'_>, b: Candidate<'_>) {
    assert_eq!(
        (a.race, a.build.level(), a.full_plate),
        (b.race, b.build.level(), b.full_plate)
    );
    let gear = |c: Candidate<'_>| {
        let [v] = c.items else { panic!() };
        (
            v.strength,
            v.ratings,
            v.armor,
            v.bonus_armor,
            c.weapons.map(|w| [w.min, w.max, w.dps, w.speed]),
        )
    };
    assert_eq!(gear(a), gear(b));
    let rank = |c: Candidate<'_>| {
        c.build
            .static_priority(c.race, c.items, c.full_plate, c.weapons)
            .unwrap()
    };
    assert_eq!(rank(a), rank(b));
}

#[test]
fn three_controls_match_the_original_inputs_and_rune_scope() {
    let mut ranks = thane::selected();
    // The archived fixture expanded FULL at maximum level. At 81 only
    // the first stage of Rampaging Berserker is available.
    ranks.retain(|(entry, _)| !matches!(entry, 137003 | 137002));
    let build = thane::control(&ranks, 0);
    let mid1 = mid::speed_profile(1);
    let mid2 = mid::speed_profile(2);
    for ((id, text), expected) in
        ORIGINAL
            .into_iter()
            .zip([thane::candidate(&build), mid1.candidate(), mid2.candidate()])
    {
        let p = id.load_static(text).unwrap();
        assert_same(p.candidate(), expected);
        assert_eq!(
            (p.branch(), p.entries()),
            if id == Control::Elkardia {
                (Branch::Thane, 68)
            } else {
                (Branch::Slayer, 75)
            }
        );
        if id == Control::Mid2 {
            assert_eq!(
                p.excluded_omnium(),
                [
                    (136822, 1),
                    (136823, 1),
                    (136817, 1),
                    (136818, 1),
                    (136814, 1)
                ]
            );
        } else {
            assert!(p.excluded_omnium().is_empty());
        }
        for (other, _) in ORIGINAL {
            if other != id {
                assert!(other.load_static(text).is_err());
            }
        }
    }
}

#[test]
fn generated_order_and_whitespace_never_change_a_slot_or_hide_a_stale_variant() {
    let mut state = 0x923c_112a_u32;
    for (id, text) in ORIGINAL {
        let base = id.load_static(text).unwrap();
        let mut lines: Vec<_> = text.lines().collect();
        for key in SLOT_NAMES {
            for i in (1..lines.len()).rev() {
                state = state.wrapping_mul(1664525).wrapping_add(1013904223);
                lines.swap(i, state as usize % (i + 1));
            }
            let reordered = lines
                .iter()
                .map(|s| format!("  {s} # comment\r\n"))
                .collect::<String>();
            assert_same(
                id.load_static(&reordered).unwrap().candidate(),
                base.candidate(),
            );
            let row = lines
                .iter()
                .find(|line| line.starts_with(&format!("{key}=")))
                .unwrap();
            let stale = reordered.replacen(*row, &format!("{row},ilevel=1"), 1);
            assert_eq!(
                id.load_static(&stale).err(),
                Some(vec![Issue::Mismatch(key)])
            );
        }
    }
}
