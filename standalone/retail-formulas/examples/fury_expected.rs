//! Reproducible two-strike control using the static stock gear table only.
use retail_formulas::{
    fury::{equipped::ItemStats, Fury},
    stock,
};

fn main() {
    // Identical controlled talent effects so gear changes can be isolated.
    let fury = Fury::new(&[
        (112268, 1),
        (112292, 2),
        (112259, 1),
        (112255, 1),
        (112296, 2),
        (112266, 2),
        (112299, 2),
    ])
    .unwrap();
    println!(
        "Two abilities only, before armor, fixed talent subset. Item procs and sets excluded."
    );
    println!("gear,states,bt_per_s,rb_per_s,enrage_fraction,bt_dps,rb_dps");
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
                .dps
        });
        let r = fury.two_strikes(race, &[totals], plate, weapons).unwrap();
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
