//! Diagnostic at fixed 15% health in a disposable copy. No report inputs.
use retail_formulas::{
    armor::Armor,
    fury::{
        equipped::ItemStats,
        rotation::{
            hybrid::{Candidate, Horizon, Pull, SlayerPoll, SlayerTiming},
            Grid, Resolution,
        },
        Fury,
    },
    stock::Weapon,
};

fn main() {
    let workers = std::env::args().nth(1).unwrap().parse().unwrap();
    let builds = [false, true].map(|cold| {
        let mut active = vec![
            (112182, 1),
            (112216, 1),
            (112205, 1),
            (112261, 1),
            (112265, 1),
            (112259, 1),
            (112277, 1),
            (112268, 1),
            (112299, 2),
            (112255, 1),
            (112272, 1),
            (119112, 1),
            (117400, 1),
            (117413, 1),
            (117389, 1),
        ];
        if cold {
            active.extend([(112271, 1), (112270, 1)]);
        }
        Fury::new(&active).unwrap()
    });
    let items = [ItemStats {
        strength: 1300.,
        ratings: [600., 1000., 1000., 100.],
        ..Default::default()
    }];
    let weapon = |min, max| Weapon {
        min,
        max,
        speed: 3.6,
        dps: (min + max) / 7.2,
    };
    let (main, off) = (weapon(300., 420.), weapon(270., 378.));
    let inputs = builds.each_ref().map(|build| Candidate {
        build,
        race: "pandaren",
        items: &items,
        full_plate: false,
        weapons: [&main, &off],
        target: Armor::RAID_90.into(),
        resolution: Resolution {
            rage: Grid::Exact,
            weapon_bins: 1,
        },
    });
    let mut models =
        Horizon::prepare_thane_variable_pull(&inputs, Pull::default(), workers).unwrap();
    let ms = SlayerTiming {
        whole_ms: true,
        ..Default::default()
    };
    let queue = SlayerTiming {
        queue_ms: 250,
        ..ms
    };
    let retry = SlayerTiming {
        poll: SlayerPoll::Distributed,
        ..queue
    };
    println!("timing,seed,groups,both,dps,se,executes,blood,swings,applications,ticks,enraged_ticks,gushing_dps,rampage,blow,clap,white_dps,blood_dps,blow_dps,execute_dps,rampage_dps,clap_dps,lightning_dps,whirlwind_dps");
    for (name, timing) in [
        ("precise", SlayerTiming::default()),
        ("ms", ms),
        ("queue", queue),
        ("retry", retry),
    ] {
        for h in &mut models {
            h.set_variable_timing(timing).unwrap();
        }
        for i in 0..16 {
            let seed = 6250011 + i * 1021;
            let groups = 96;
            let scores = Horizon::compare(&models, 1_200_000_000, seed, groups, workers)
                .unwrap()
                .0;
            assert_eq!(scores.len(), 2);
            for (both, f) in scores.iter().enumerate() {
                let ledger = f.slayer_audit;
                assert_eq!(f.avatar_casts + f.reck_casts, 0.);
                assert!(f.execute_casts > 0.);
                let ticks = ledger.gushing_ticks;
                assert_eq!(ticks[1..], [[0.; 8]; 10]);
                assert_eq!(ticks[0][2..], [0.; 6]);
                let [down, up, ..] = ticks[0];
                assert_eq!(up > 0. && down > 0., both == 1);
                println!(
                    "{name},{seed},{groups},{both},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{}",
                    f.dps,
                    f.standard_error,
                    f.execute_casts,
                    ledger.blood_casts,
                    ledger.swings,
                    f.gushing_applications,
                    down + up,
                    up,
                    f.gushing_dps,
                    f.rampage_casts,
                    ledger.blow_casts,
                    f.clap_casts,
                    ledger.white / 1200.,
                    ledger.blood / 1200.,
                    ledger.blow / 1200.,
                    ledger.execute / 1200.,
                    ledger.rampage / 1200.,
                    f.clap_dps,
                    f.lightning_dps,
                    ledger.whirlwind / 1200.
                );
            }
        }
    }
}
