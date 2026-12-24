use retail_formulas::{ratings::Ratings, spell};

#[test]
fn live_secondary_and_leech_breakpoints() {
    let mut cases = 0;
    for line in include_str!("ratings.csv").lines().skip(1) {
        let (race, fields) = line.split_once(',').unwrap();
        let data: Vec<f64> = fields.split(',').map(|s| s.parse().unwrap()).collect();
        let r = Ratings {
            leech: data[4],
            ..Ratings::secondary(data[..4].try_into().unwrap())
        };
        let b = match race {
            "human" => r.human(),
            "orc" => r.convert([1.; 4]),
            _ => panic!(),
        }
        .unwrap();
        let mastery = spell(76856).unwrap().effects[2].sp;
        let predicted = [
            0.05 + b.crit,
            0.05 + b.crit,
            b.haste,
            1. / (1. + b.haste),
            (8. + b.mastery_points) * mastery / 100.,
            b.damage_versatility,
            b.healing_versatility,
            b.mitigation_versatility,
            b.leech,
        ];
        assert_eq!(data.len(), predicted.len() + 5);
        for (i, (x, y)) in predicted.into_iter().zip(&data[5..]).enumerate() {
            assert!(
                (x - y).abs() < 1e-12,
                "case {cases} {race} field {i} {x} != {y}"
            );
        }
        cases += 1;
    }
    assert_eq!(cases, 38);
}

#[test]
fn base_attributes_cover_all_live_specs() {
    use retail_formulas::{ratings::Attributes, SPECS};
    assert_eq!(SPECS.len(), 40);
    for spec in SPECS {
        let stats = Attributes::base(spec.id, 0).unwrap();
        assert!(
            stats.strength > 0 && stats.agility > 0 && stats.stamina > 0 && stats.intellect > 0
        );
        assert_eq!(stats, Attributes::base(spec.id, 1).unwrap());
    }
    assert_eq!(
        Attributes::base(72, 1).unwrap(),
        Attributes {
            strength: 620,
            agility: 428,
            stamina: 4600,
            intellect: 422
        }
    );
    assert_eq!(
        Attributes::base(72, 24).unwrap(),
        Attributes {
            strength: 620,
            agility: 426,
            stamina: 4602,
            intellect: 422
        }
    );
    assert_eq!(
        Attributes::base(72, 3).unwrap(),
        Attributes {
            strength: 622,
            agility: 426,
            stamina: 4601,
            intellect: 421
        }
    );
    for (spec, race) in [(0, 1), (72, 23), (72, 33)] {
        assert!(Attributes::base(spec, race).is_err());
    }
}
