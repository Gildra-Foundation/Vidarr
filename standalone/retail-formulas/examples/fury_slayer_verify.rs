//! MID1|MID2 SEED WORKERS NEW_DIR [reference|full|refine] [unhinged|haste] [ms|queue|ms-queue|response|berserk|async|mean|distributed]
//! Optional final --loss-pp=N in refine mode stops after confirmation
//! when the leader's potential loss within the measured bands is <= N.
//! With neither stage argument, persist the shortlist before rechecking it.
//! The separate reference command never opens the earlier prediction.
#[allow(dead_code)]
#[path = "support/mid.rs"]
mod mid;
#[path = "support/timing.rs"]
mod timing;
use retail_formulas::fury::rotation::hybrid::{Horizon, Ranked};
use std::{
    fs::{self, File},
    io::{BufWriter, Write},
    path::Path,
};

const HEADER: &str = concat!(
    "omit\tentries\tseed\tcount\tdps\tse\tgain_pct\tgain_se_pp\t",
    "paired_dps\trank\tcontender\treap_dps"
);

fn save(
    path: &Path,
    rows: &[Ranked],
    profiles: &[mid::Profile],
    unhinged: bool,
) -> std::io::Result<()> {
    let mut out = BufWriter::new(File::create_new(path)?);
    let extra = if unhinged { mid::UNHINGED_FIELDS } else { "" };
    writeln!(out, "{HEADER}{extra}")?;
    for row in rows {
        let s = row.standing;
        let f = row.forecast;
        let profile = &profiles[s.index];
        write!(
            out,
            "{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}",
            profile.omission(&profiles[0]),
            profile.included.len(),
            row.seed,
            row.groups,
            f.dps,
            f.standard_error,
            s.gain_pct,
            s.standard_error_pp,
            s.paired_dps,
            row.rank,
            u8::from(s.contender),
            f.reap_dps
        )?;
        if unhinged {
            for value in mid::unhinged_metrics(&f) {
                write!(out, "\t{value}")?;
            }
        }
        writeln!(out)?;
    }
    out.flush()?;
    out.get_ref().sync_all()
}

fn main() -> std::io::Result<()> {
    let mut args: Vec<_> = std::env::args().skip(1).collect();
    let tolerance = args
        .last()
        .and_then(|s| s.strip_prefix("--loss-pp="))
        .map(|s| s.parse::<f64>().unwrap());
    if let Some(pp) = tolerance {
        assert!(pp.is_finite() && pp >= 0.);
        args.pop();
    }
    let timing = if args.len() > 5 && args[args.len() - 2] == "haste" {
        args.pop()
    } else {
        None
    };
    let haste = args.len() > 4 && args.last().is_some_and(|s| s == "haste");
    let unhinged = haste || (args.len() > 4 && args.last().is_some_and(|s| s == "unhinged"));
    if unhinged {
        args.pop();
    }
    let refine = haste && args.len() == 5 && args[4] == "refine";
    assert!(tolerance.is_none() || refine);
    if refine {
        args.pop();
    }
    assert!(
        args.len() == 4 || (args.len() == 5 && matches!(args[4].as_str(), "reference" | "full"))
    );
    let profile = match args[0].as_str() {
        "MID1" => 1,
        "MID2" => 2,
        _ => panic!("expected MID1 or MID2"),
    };
    let seed = args[1].parse().unwrap();
    let workers = args[2].parse().unwrap();
    let dir = Path::new(&args[3]);
    fs::create_dir(dir)?;
    let profiles = if haste {
        mid::speed_controls(profile)
    } else {
        mid::reap_controls(profile, unhinged)
    };
    let inputs = profiles
        .iter()
        .map(mid::Profile::candidate)
        .collect::<Vec<_>>();
    let mut models = if haste {
        Horizon::prepare_slayer_variable_charge(&inputs, workers)
    } else {
        Horizon::prepare_slayer_charge(&inputs, workers)
    }
    .unwrap();
    timing::apply(&mut models, timing.as_deref());
    if args.len() == 5 {
        // Compare equal precision on every retained row using the exact
        // same confirmation blocks. Reference uses a separate larger range.
        let (file, count) = if args[4] == "full" {
            ("full.tsv", 4096)
        } else {
            ("reference.tsv", if haste { 16384 } else { 32768 })
        };
        let reference = Horizon::screen(&models, 120_000_000, seed, count, workers, 1, 2.).unwrap();
        return save(&dir.join(file), reference.ranking(), &profiles, unhinged);
    }
    let trial = Horizon::screen(&models, 120_000_000, seed, 512, workers, 5, 2.).unwrap();
    save(
        &dir.join("screen.tsv"),
        trial.ranking(),
        &profiles,
        unhinged,
    )?;
    let verified = trial.confirm(4096, workers).unwrap();
    save(
        &dir.join("verify.tsv"),
        verified.ranking(),
        &profiles,
        unhinged,
    )?;
    // A single optional retry. If even this budget cannot resolve a
    // winner, keep all flags visible rather than breaking ties by seed.
    if refine
        && tolerance.is_none_or(|pp| verified.potential_loss_pp() > pp)
        && verified
            .ranking()
            .iter()
            .filter(|r| r.standing.contender)
            .count()
            > 1
    {
        let close = verified.verify(16384, workers).unwrap();
        save(&dir.join("refine.tsv"), &close, &profiles, unhinged)?;
    }
    Ok(())
}
