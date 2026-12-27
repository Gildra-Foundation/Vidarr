//! Reproducible, mutually exclusive Fury controls using the static stock gear table only.
use retail_formulas::{
    fury::{equipped::ItemStats, Fury},
    stock,
};

fn main() {
    // Identical controlled talent effects so gear changes can be isolated.
    let sustain = match std::env::args().skip(1).collect::<Vec<_>>().as_slice() {
        [] => false,
        [arg] if arg == "--sustain" => true,
        _ => panic!("usage: fury_expected [--sustain]"),
    };
    let entries: &[(u32, u8)] = if sustain {
        &[
            (112182, 1),
            (112216, 1),
            (112272, 1),
            (112277, 1),
            (119112, 1),
        ]
    } else {
        &[
            (112268, 1),
            (112292, 2),
            (112259, 1),
            (112255, 1),
            (112296, 2),
            (112266, 2),
            (112299, 2),
        ]
    };
    let fury = Fury::new(entries).unwrap();
    if sustain {
        println!(
            "Synchronized hands and Rampage only, before armor. Item procs and sets excluded."
        );
        println!("gear,states,rage_per_s,refund_per_s,waste_per_s,spent_per_s,rampage_per_s,enrage_fraction,white_dps,rampage_dps");
    } else {
        println!(
            "Two abilities only, before armor, fixed talent subset. Item procs and sets excluded."
        );
        println!("gear,states,bt_per_s,rb_per_s,enrage_fraction,bt_dps,rb_dps");
    }
    for (name, race) in [
        ("MID1_Warrior_Fury", "pandaren"),
        ("MID2_Warrior_Fury", "dwarf"),
    ] {
        let gear = stock::profile(name).unwrap().gear().unwrap();
        let stats = gear.totals();
        let ratings = gear.ratings();
        let totals = ItemStats {
            strength: stats[0].into(),
            ratings: [
                ratings.crit,
                ratings.haste,
                ratings.mastery,
                ratings.versatility,
            ],
            armor: stats[36].into(),
            bonus_armor: stats[37].into(),
        };
        let plate = gear
            .items()
            .filter(|i| matches!(i.slot, 0 | 2 | 4..=9))
            .all(|i| (i.class, i.subclass) == (4, 4));
        let weapons = [14, 15].map(|slot| {
            gear.items()
                .find(|i| i.slot == slot)
                .unwrap()
                .weapon
                .as_ref()
                .unwrap()
        });
        if sustain {
            let r = fury
                .rampage_sustain(race, &[totals], plate, weapons)
                .unwrap();
            println!(
                "{name},{},{:.6},{:.6},{:.6},{:.6},{:.6},{:.6},{:.2},{:.2}",
                r.states,
                r.generated_per_second,
                r.refunded_per_second,
                r.wasted_per_second,
                r.spent_per_second,
                r.uses_per_second,
                r.enrage_uptime,
                r.weapon_dps,
                r.rampage_dps
            );
            continue;
        }
        let r = fury
            .two_strikes(race, &[totals], plate, weapons.map(|w| w.dps))
            .unwrap();
        println!(
            "{name},{},{:.6},{:.6},{:.6},{:.2},{:.2}",
            r.states,
            r.bloodthirst_per_second,
            r.raging_blow_per_second,
            r.enrage_uptime,
            r.bloodthirst_dps,
            r.raging_blow_dps
        );
    }
}
