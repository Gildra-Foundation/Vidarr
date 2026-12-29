//! Run one M70 static control. Usage: Elkardia|MID1|MID2 PROFILE WORKERS SEED GROUPS
#[path = "support/profile.rs"]
mod profile;

use retail_formulas::fury::{
    profile::Control,
    rotation::hybrid::{Comparison, SlayerTiming},
};
use std::{env, fs, io};

fn main() -> io::Result<()> {
    let args: Vec<_> = env::args().skip(1).collect();
    let invalid = || {
        io::Error::new(
            io::ErrorKind::InvalidInput,
            "expected Elkardia|MID1|MID2 PROFILE WORKERS SEED GROUPS",
        )
    };
    let [name, path, workers, seed, groups] = args.as_slice() else {
        return Err(invalid());
    };
    let control = match name.as_str() {
        "Elkardia" => Control::Elkardia,
        "MID1" => Control::Mid1,
        "MID2" => Control::Mid2,
        _ => return Err(invalid()),
    };
    let p = profile::checked(control, &fs::read_to_string(path)?)?;
    let config = Comparison {
        branch: p.branch(),
        timing: SlayerTiming::M70,
        duration_us: 120_000_000,
        workers: workers.parse().map_err(|_| invalid())?,
        seed: seed.parse().map_err(|_| invalid())?,
        groups: groups.parse().map_err(|_| invalid())?,
        batch_size: 1,
    };
    let actor = p.candidate();
    let result = config
        .compare(&[actor])
        .map_err(|e| io::Error::other(format!("{e:?}")))?[0];
    let omitted = p
        .excluded_omnium()
        .iter()
        .map(|(id, rank)| format!("{id}@{rank}"))
        .collect::<Vec<_>>()
        .join(",");
    println!("profile\tlevel\trace\tbranch\tentries\titem_effects\tsets\texcluded_omnium\tseed\tgroups\tdps\tse");
    println!(
        "{name}\t{}\t{}\t{:?}\t{}\toff\toff\t{omitted}\t{}\t{}\t{}\t{}",
        actor.build.level(),
        actor.race,
        p.branch(),
        p.entries(),
        config.seed,
        config.groups,
        result.dps,
        result.standard_error
    );
    Ok(())
}
