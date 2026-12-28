//! Hold the two closest talent selections fixed. Vary one timing
//! assumption at a time with an independent paired stream per profile.
#[allow(dead_code)]
#[path = "support/mid.rs"]
mod mid;
use retail_formulas::fury::rotation::hybrid::{Horizon, SlayerPoll, SlayerTiming};

const OMIT: [u32; 2] = [112198, 118850];
const GROUPS: usize = 8192;

fn clocks() -> [(&'static str, SlayerTiming); 10] {
    let t = SlayerTiming::M70_FIXED;
    let ideal = SlayerTiming::default();
    let aura = |ms| SlayerTiming {
        berserk_ms: ms,
        executioner_ms: ms,
        frenzy_ms: ms,
        ..t
    };
    [
        ("ideal", ideal),
        (
            "queue",
            SlayerTiming {
                whole_ms: true,
                queue_ms: 250,
                ..ideal
            },
        ),
        ("response", aura(0)),
        ("async", t),
        ("lag4", SlayerTiming { lag_ms: 4, ..t }),
        ("lag6", SlayerTiming { lag_ms: 6, ..t }),
        (
            "poll90",
            SlayerTiming {
                poll: SlayerPoll::FixedMs(90),
                ..t
            },
        ),
        (
            "poll110",
            SlayerTiming {
                poll: SlayerPoll::FixedMs(110),
                ..t
            },
        ),
        ("aura25", aura(25)),
        ("aura35", aura(35)),
    ]
}

fn main() {
    let workers = std::env::args().nth(1).map_or(4, |s| s.parse().unwrap());
    println!("profile,timing,seed,groups,seconds,base,without_pair,gain_pct,gain_se_pp,bolt_casts,bolt_dps,base_lock_s,other_lock_s");
    for index in 1..=2 {
        let p = mid::speed_controls(index);
        let other = p.iter().find(|x| x.omitted == OMIT).unwrap();
        let inputs = [p[0].candidate(), other.candidate()];
        let mut models = Horizon::prepare_slayer_variable_charge(&inputs, workers).unwrap();
        let seed = 501071 + index as u64;
        for (name, clock) in clocks() {
            for m in &mut models {
                m.set_slayer_timing(clock).unwrap();
            }
            let (rows, gains) =
                Horizon::compare(&models, 120_000_000, seed, GROUPS, workers).unwrap();
            let a = rows[0];
            let b = rows[1];
            let g = gains[0];
            assert!(a.bolt_casts > 0. && a.bolt_dps > 0.);
            assert_eq!((b.bolt_casts, b.bolt_dps), (0., 0.));
            println!(
                "MID{index},{name},{seed},{GROUPS},120,{},{},{},{},{},{},{},{}",
                a.dps,
                b.dps,
                g.percent,
                g.standard_error_pp,
                a.bolt_casts,
                a.bolt_dps,
                a.locked_seconds,
                b.locked_seconds
            );
        }
    }
}
