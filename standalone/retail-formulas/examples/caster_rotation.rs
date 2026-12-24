use retail_formulas::caster_rotation::Rotation;
fn main() -> Result<(), retail_formulas::Error> {
    println!("spec\tprofile\tremoved\tdps\tperiodic\tpet\tseconds");
    for spec in [63, 64, 258, 265, 266] {
        let plan = Rotation::stock(spec)?;
        for (removed, result) in plan
            .paired(32768, 610000000 + 10000 * spec as u64)?
            .into_iter()
            .enumerate()
        {
            if std::env::args().nth(1).as_deref() == Some("--details") && removed == 0 {
                for (action, count) in &result.actions {
                    eprintln!("{spec}\tcast\t{action}\t{count:.3}");
                }
                for (src, dps) in plan.sources.iter().zip(&result.per_source) {
                    if *dps > 0. {
                        eprintln!(
                            "{spec}\t{}\t{}\t{}\t{}\t{dps:.3}",
                            if src.periodic { "tick" } else { "impact" },
                            src.pet.unwrap_or("player"),
                            src.action,
                            src.spell
                        );
                    }
                }
            }
            let (mut ticks, mut pets) = (0., 0.);
            for (src, dps) in plan.sources.iter().zip(&result.per_source) {
                if src.periodic {
                    ticks += dps
                }
                if src.pet.is_some() {
                    pets += dps
                }
            }
            println!(
                "{spec}\t{}\t{}\t{:.6}\t{ticks:.6}\t{pets:.6}\t{:.6}",
                plan.profile_hash, removed as u8, result.dps, result.mean_seconds
            );
        }
    }
    Ok(())
}
