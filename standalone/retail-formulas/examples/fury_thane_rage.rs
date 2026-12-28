//! WORKERS GROUPS SEED. Paired Thunder controls at fixed gear, 120 s.
//! Run with --features slayer-audit to include the independent ledger.
#[path = "support/thane.rs"]
mod thane;
use retail_formulas::fury::rotation::hybrid::{Horizon, SlayerTiming};

const SECONDS: u64 = 120;
const CLAP: u32 = 112205;
const BLAST: u32 = 117382;
const CRASH: u32 = 117413;
const AVATAR: u32 = 112285;
const SNAP: u32 = 118833;
const FLASH: u32 = 117394;

fn main() {
    let mut args = std::env::args().skip(1);
    let workers = args.next().unwrap().parse().unwrap();
    let groups = args.next().unwrap().parse().unwrap();
    let seed = args.next().unwrap().parse().unwrap();
    assert!(args.next().is_none());
    print!("base,extra,seed,groups,dps,se,gain_pct,gain_se_pp,claps,blasts,rampages,executes,odyn_casts,reck_seconds,avatar_seconds,clap,blast,lightning,rend,wounds,bath,odyn");
    #[cfg(feature = "slayer-audit")]
    print!(",blood_casts,blow_casts,raw,waste,rage,rampage_spent,execute_spent,thunder_spent,final_rage,auto,charge,rampage,blood,blow,execute");
    println!();
    // In each contrast change just one input. Charge and both clocks
    // are untouched. No assumed stacking or activation rate.
    for (name, fixed, extra, omit) in [
        ("clap", &[CLAP][..], BLAST, 0),
        ("crash", &[CLAP, CRASH], BLAST, 0),
        ("crash_no_rend", &[CLAP, CRASH], BLAST, 137472),
        ("blast", &[CLAP, BLAST], CRASH, 0),
        ("avatar", &[CLAP, CRASH, BLAST], AVATAR, 0),
        ("flash", &[CLAP, CRASH, BLAST, AVATAR], FLASH, 0),
        ("snap", &[CLAP, CRASH, BLAST, AVATAR], SNAP, 0),
        ("snap_no_storm", &[CLAP, CRASH, BLAST, AVATAR], SNAP, 117402),
    ] {
        let mut entries = thane::selected();
        entries.extend(fixed.iter().map(|&id| (id, 1)));
        let base = thane::control(&entries, omit);
        entries.push((extra, 1));
        let changed = thane::control(&entries, omit);
        let inputs = [&base, &changed].map(thane::candidate);
        let mut models = Horizon::prepare_thane_variable_charge(&inputs, workers).unwrap();
        for m in &mut models {
            m.set_variable_timing(SlayerTiming::M70).unwrap();
        }
        let (rows, gains) =
            Horizon::compare(&models, SECONDS * 1_000_000, seed, groups, workers).unwrap();
        for (i, r) in rows.iter().enumerate() {
            let (id, delta, se) = if i == 0 {
                (0, 0., 0.)
            } else {
                (extra, gains[0].percent, gains[0].standard_error_pp)
            };
            print!(
                "{name},{id},{seed},{groups},{},{},{delta},{se}",
                r.dps, r.standard_error
            );
            for v in [
                r.clap_casts,
                r.blast_casts,
                r.rampage_casts,
                r.execute_casts,
                r.odyn_casts,
                r.reck_seconds,
                r.avatar_seconds,
                r.clap_dps,
                r.blast_dps,
                r.lightning_dps,
                r.rend_dps,
                r.wounds_dps,
                r.bloodbath_dot_dps,
                r.odyn_dps,
            ] {
                print!(",{v}");
            }
            #[cfg(feature = "slayer-audit")]
            {
                let t = SECONDS as f64;
                let a = r.slayer_audit;
                let direct =
                    [a.white, a.charge, a.rampage, a.blood, a.blow, a.execute].map(|d| d / t);
                let rest = r.clap_dps
                    + r.blast_dps
                    + r.lightning_dps
                    + r.rend_dps
                    + r.wounds_dps
                    + r.bloodbath_dot_dps
                    + r.odyn_dps;
                assert!((r.dps - direct.iter().sum::<f64>() - rest).abs() < 1e-6);
                assert!((a.rage + a.wasted_rage - a.raw_rage).abs() < 1e-6);
                assert!(
                    (a.rage - a.rampage_spent - a.execute_spent - a.thunder_spent - a.final_rage)
                        .abs()
                        < 1e-6
                );
                for v in [
                    a.blood_casts,
                    a.blow_casts,
                    a.raw_rage,
                    a.wasted_rage,
                    a.rage,
                    a.rampage_spent,
                    a.execute_spent,
                    a.thunder_spent,
                    a.final_rage,
                ]
                .into_iter()
                .chain(direct)
                {
                    assert!(v.is_finite() && v >= 0.);
                    print!(",{v}");
                }
            }
            println!();
        }
    }
}
