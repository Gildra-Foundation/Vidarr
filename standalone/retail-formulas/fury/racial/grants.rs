use super::*;

fn fields((s, raw): (Precombat, f64)) -> [f64; 9] {
    [
        s.strength,
        s.attack_power,
        s.armor,
        s.crit,
        s.attack_haste,
        s.mastery_points,
        s.mastery,
        s.damage_versatility,
        raw,
    ]
}

#[test]
fn aggregate_before_truncating_the_three_stacks() {
    // At 81 and 90 the two rounding orders happen to coincide. Use
    // the level-82 scale without admitting a level-82 Fury profile.
    assert_eq!(fireblood(crate::market_set::item_scale(82).unwrap()), 89.);
}

#[test]
fn scaled_grants_equal_matching_gear_before_rounding_and_multipliers() {
    let mut state = 0x692265u32;
    for (level, base, grant, rating) in [(81, 194., 78., 69.), (90, 622., 252., 224.)] {
        let f = Fury::at_level(&[(137004, 1), (134033, 1)], level).unwrap();
        let dwarf = "dark_iron_dwarf";
        let orc = "maghar_orc";
        assert_eq!(f.race_id(dwarf), Ok(12));
        assert_eq!(f.race_id(orc), Ok(14));
        assert_eq!(f.precombat(dwarf, &[], false).unwrap().strength, base);
        assert_eq!(f.precombat(orc, &[], false).unwrap().strength, base + 1.);
        for i in 0..1024 {
            state = state.wrapping_mul(1664525).wrapping_add(1013904223);
            let stacks = (i % 11) as u8;
            let plate = i % 2 == 0;
            let top = i % 4;
            let next = (top + 1 + (i / 4) % 3) % 4;
            let mut first = ItemStats {
                strength: f64::from(state % 20000) / 4.,
                armor: f64::from(state % 2000),
                ratings: [f64::from(state % 12000) / 4.; 4],
                ..Default::default()
            };
            first.ratings[next] += 150.;
            let mut second = ItemStats::default();
            second.ratings[top] = 170.;
            let items = [first, second];
            for (race, slot, stat) in [(dwarf, 1, None), (orc, 1, Some(top)), (orc, 2, Some(next))]
            {
                let mut expected = items;
                if let Some(r) = stat {
                    expected[1].ratings[r] += rating;
                } else {
                    expected[1].strength += grant;
                }
                assert_eq!(
                    fields(
                        f.precombat_effect(race, &items, plate, stacks, slot)
                            .unwrap()
                    ),
                    fields(
                        f.precombat_with_berserk(race, &expected, plate, stacks)
                            .unwrap()
                    )
                );
            }
        }
    }
}

#[test]
fn tied_ratings_keep_the_m70_spell_order_after_rounding() {
    let f = Fury::new(&[]).unwrap();
    let project = |ratings, slot| {
        f.precombat_effect(
            "maghar_orc",
            &[ItemStats {
                ratings,
                ..Default::default()
            }],
            false,
            0,
            slot,
        )
    };
    // Resolve each rank independently by counting strict predecessors
    // and earlier equally rated spells. Include ties created by rounding
    // and the actual helmet 1860761620 from US 1151.
    for ratings in (0..256)
        .map(|key| std::array::from_fn(|i| ((key >> (2 * i)) & 3) as f64 + (i as f64) * 0.125))
        .chain([[0.; 4], [445., 226., 275., 275.], [1., 2., 3., 1.5]])
    {
        let rounded = ratings.map(f64::round);
        for i in 0..4 {
            let before = (0..4)
                .filter(|&j| rounded[j] > rounded[i] || (rounded[j] == rounded[i] && j < i))
                .count();
            if before < 2 {
                let mut expected = ratings;
                expected[i] += 224.;
                assert_eq!(
                    fields(project(ratings, before + 1).unwrap()),
                    fields(project(expected, 0).unwrap()),
                    "{ratings:?} stat {i}"
                );
            }
        }
    }
    for invalid in [f64::NAN, f64::INFINITY, -1.] {
        assert!(matches!(project([invalid; 4], 1), Err(Error::Stats)));
    }
    let top = [40., 40.25, 39., 20.];
    let (a, _) = project(top, 1).unwrap();
    let (b, _) = project(top, 2).unwrap();
    assert!(a.crit > b.crit && b.attack_haste < a.attack_haste);
    assert!(matches!(project(top, 3), Err(Error::Entry)));
    assert!(matches!(
        f.precombat_effect("dark_iron_dwarf", &[], false, 0, 2),
        Err(Error::Entry)
    ));
}
